use rust_decimal::Decimal;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::str::FromStr;

const BOUNDARY: &str = "Candidate identity associations and partitioned task-economics projections only; not a verified bill, cross-grain/currency total, or LLMOps dashboard. Unresolved, ambiguous, unknown-cost and unknown-currency records remain open.";

fn truthy(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::Bool(v)) => *v,
        Some(Value::Number(n)) => n.as_f64().map(|x| x != 0.0).unwrap_or(false),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn py_str(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(v) => if *v { "True".into() } else { "False".into() },
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        other => other.to_string(),
    }
}

fn text(value: Option<&Value>) -> String {
    if !truthy(value) { return String::new(); }
    py_str(value.unwrap()).trim().to_string()
}

fn external(row: &Value, field: &str) -> String {
    let direct = text(row.get(field));
    if !direct.is_empty() { return direct; }
    text(row.get("external_ids").and_then(|v| v.get(field)))
}

fn object_id(kind: &str, row: &Value) -> String {
    match kind {
        "Request" => { let v = text(row.get("id")); if v.is_empty() { text(row.get("request_id")) } else { v } }
        "Span" => { let v = text(row.get("id")); if v.is_empty() { text(row.get("span_id")) } else { v } }
        "Operation" => {
            let a = text(row.get("economic_operation_id"));
            let b = if a.is_empty() { text(row.get("operation_id")) } else { a };
            if b.is_empty() { text(row.get("id")) } else { b }
        }
        "Attempt" => { let v = text(row.get("attempt_id")); if v.is_empty() { text(row.get("id")) } else { v } }
        _ => { let v = text(row.get("task_id")); if v.is_empty() { text(row.get("id")) } else { v } }
    }
}

fn identity_component(value: &str) -> String {
    let mut out = String::new();
    for b in value.as_bytes() {
        if (*b >= 65 && *b <= 90) || (*b >= 97 && *b <= 122) || (*b >= 48 && *b <= 57) || b"-._~".contains(b) {
            out.push(*b as char);
        } else { out.push_str(&format!("%{:02X}", b)); }
    }
    out
}

fn json_default(value: &Value) -> String {
    match value {
        Value::Array(items) => format!("[{}]", items.iter().map(json_default).collect::<Vec<_>>().join(", ")),
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect(); keys.sort();
            format!("{{{}}}", keys.into_iter().map(|k| format!("{}: {}", Value::String(k.clone()).to_string(), json_default(&map[k]))).collect::<Vec<_>>().join(", "))
        }
        _ => value.to_string(),
    }
}

fn field_rows(mappings: &Map<String, Value>, field: &str) -> Result<Vec<Value>, String> {
    match mappings.get(field) {
        None => Ok(Vec::new()),
        Some(Value::Array(rows)) if rows.iter().all(Value::is_object) => Ok(rows.clone()),
        _ => Err(format!("identity mapping {field} must be an array of objects")),
    }
}

fn mapping_ref(field: &str, index: usize, row: &Value) -> String {
    let source = text(row.get("source_ref"));
    if source.is_empty() { format!("mapping:{field}/{index}") } else { source }
}

fn provenance(field: &str, index: usize, row: &Value) -> Value {
    let reference = mapping_ref(field, index, row);
    json!({"mapping_ref": reference, "source_ref": reference})
}

fn index_rows(rows: &[Value], key: impl Fn(&Value) -> String) -> HashMap<String, Vec<usize>> {
    let mut out: HashMap<String, Vec<usize>> = HashMap::new();
    for (i, row) in rows.iter().enumerate() { out.entry(key(row)).or_default().push(i); }
    out
}

fn pair_key(a: &str, b: &str) -> String { format!("{a}\u{1}{b}") }
fn charge_key_string(canonical: Option<&str>, source: &str, charge_id: &str) -> String {
    match canonical { Some(c) => format!("canonical\u{1}{c}"), None => format!("source\u{1}{source}\u{1}{charge_id}") }
}
fn part_key(task: &str, grain: &str, currency: &str) -> String { format!("{task}\u{1}{grain}\u{1}{currency}") }
fn partition_ref(key: &(String, String, String)) -> Value { json!({"task_id":key.0,"grain":key.1,"currency":if key.2.is_empty(){Value::Null}else{json!(key.2)}}) }

#[derive(Clone)]
struct ChainItem { kind: String, id: String, row: Value, field: String, index: usize }

struct State {
    objects: BTreeMap<String, Vec<Value>>,
    object_keys: HashMap<String, String>,
    edges: Vec<Value>, edge_keys: HashSet<String>,
    associations: Vec<Value>, open_items: Vec<Value>,
}

impl State {
    fn add_object(&mut self, kind: &str, row: &Value, field: &str, index: usize) -> Result<String, String> {
        let object_id = object_id(kind, row);
        if object_id.is_empty() { return Err(format!("{kind} mapping needs an explicit id")); }
        let source = if kind == "Request" || kind == "Span" { text(row.get("source")) } else { String::new() };
        let key = format!("{kind}\u{1}{source}\u{1}{object_id}");
        let mapping_ref = mapping_ref(field, index, row);
        if let Some(existing) = self.object_keys.get(&key) {
            if existing != &mapping_ref { return Err(format!("conflicting {kind} object identity {object_id} for source {source}")); }
        }
        if !self.object_keys.contains_key(&key) {
            let mut item = Map::new(); item.insert("type".into(), json!(kind)); item.insert("id".into(), json!(object_id.clone()));
            if !source.is_empty() { item.insert("source".into(), json!(source)); }
            for name in ["task_id","operation_id","attempt_id","group","comparable_group","acceptance_rubric_ref","observed_at","quality_score","retry_cost"] {
                if let Some(v) = row.get(name) { item.insert(name.into(), v.clone()); }
            }
            if kind == "Task" && row.get("type").is_some() { item.insert("task_type".into(), row["type"].clone()); }
            item.insert("provenance".into(), provenance(field, index, row));
            self.objects.entry(kind.into()).or_default().push(Value::Object(item));
            self.object_keys.insert(key, mapping_ref);
        }
        Ok(object_id)
    }

    fn add_edge(&mut self, from_type: &str, from_id: &str, to_type: &str, to_id: &str, field: &str, index: usize, row: &Value, to_row: &Value) {
        let from_source = if from_type == "Request" || from_type == "Span" { text(row.get("source")) } else { String::new() };
        let to_source = if to_type == "Request" || to_type == "Span" { text(to_row.get("source")) } else { String::new() };
        let key = format!("{from_type}\u{1}{from_source}\u{1}{from_id}\u{1}{to_type}\u{1}{to_source}\u{1}{to_id}");
        if !self.edge_keys.insert(key) { return; }
        let mut edge = json!({"from_type":from_type,"from_id":from_id,"to_type":to_type,"to_id":to_id,"provenance":provenance(field,index,row)}).as_object().unwrap().clone();
        if !from_source.is_empty() { edge.insert("from_source".into(), json!(from_source)); }
        if !to_source.is_empty() { edge.insert("to_source".into(), json!(to_source)); }
        self.edges.push(Value::Object(edge));
    }
}

fn cost_missing(value: Option<&Value>) -> bool { matches!(value, None | Some(Value::Null)) || value == Some(&Value::String(String::new())) }

fn signature(row: &Value) -> (Option<String>, Option<String>) {
    let cost = row.get("cost");
    let amount = if cost_missing(cost) { None } else {
        let raw = match cost { Some(Value::String(s)) => s.clone(), Some(v) => py_str(v), None => String::new() };
        match Decimal::from_str(raw.trim()) { Ok(d) => Some(d.to_string()), Err(_) => Some(format!("invalid:{raw}")) }
    };
    let currency = { let c = text(row.get("currency")).to_uppercase(); if c.is_empty() { None } else { Some(c) } };
    (amount, currency)
}

pub fn associate_pre_economics(input: &Value) -> Result<Value, String> {
    let mappings_obj = input.get("mappings").and_then(Value::as_object).ok_or("mappings must be an object")?;
    let documents = input.get("documents").and_then(Value::as_array).ok_or("documents must be an array")?;
    let mut rows = HashMap::new();
    for field in ["requests","spans","attempts","operations","tasks","observations"] { rows.insert(field.to_string(), field_rows(mappings_obj, field)?); }
    let requests = rows.get("requests").unwrap(); let spans = rows.get("spans").unwrap();
    let attempts = rows.get("attempts").unwrap(); let operations = rows.get("operations").unwrap(); let tasks = rows.get("tasks").unwrap(); let observations_rows = rows.get("observations").unwrap();
    let requests_index = index_rows(requests, |r| pair_key(&text(r.get("source")), &external(r, "request_id")));
    let spans_index = index_rows(spans, |r| pair_key(&text(r.get("source")), &external(r, "span_id")));
    let attempts_index = index_rows(attempts, |r| text(r.get("attempt_id")));
    let operations_index = index_rows(operations, |r| { let econ = text(r.get("economic_operation_id")); if econ.is_empty() { text(r.get("operation_id")) } else { econ } });
    let tasks_index = index_rows(tasks, |r| text(r.get("task_id")));
    let mut direct_by_source: HashMap<String, Vec<(usize, Vec<(String,String)>)>> = HashMap::new();
    for (idx, row) in observations_rows.iter().enumerate() {
        let mut items = Vec::new();
        if let Some(ext) = row.get("external_ids").and_then(Value::as_object) {
            for (k, v) in ext { let value = text(Some(v)); if !value.is_empty() { items.push((k.clone(), value)); } }
        }
        if !items.is_empty() { direct_by_source.entry(text(row.get("source"))).or_default().push((idx, items)); }
    }
    let mut canonical_charges = HashMap::new();
    for row in field_rows(mappings_obj, "charge_mappings")? {
        let source = text(row.get("source")); let charge_id = text(row.get("charge_id")); let canonical = text(row.get("canonical_charge_id"));
        if source.is_empty() || charge_id.is_empty() || canonical.is_empty() { return Err("charge mappings require source, charge_id and canonical_charge_id".into()); }
        let key = pair_key(&source, &charge_id);
        if canonical_charges.get(&key).map(|v: &String| v != &canonical).unwrap_or(false) { return Err(format!("conflicting canonical charge mapping for {source}:{charge_id}")); }
        canonical_charges.insert(key, canonical);
    }
    let mut attributions: HashMap<String, Value> = HashMap::new();
    for row in field_rows(mappings_obj, "charge_attributions")? {
        let source = text(row.get("source")); let charge_id = text(row.get("charge_id")); let canonical = text(row.get("canonical_charge_id")); let task_id = text(row.get("task_id"));
        let grain_value = text(row.get("grain")); let grain = if grain_value.is_empty() { Value::Null } else { json!(grain_value) };
        if task_id.is_empty() || (canonical.is_empty() && (source.is_empty() || charge_id.is_empty())) { return Err("charge attributions require task_id and either canonical_charge_id or source + charge_id".into()); }
        if !canonical.is_empty() && !charge_id.is_empty() { return Err("charge attribution must use either canonical_charge_id or source + charge_id".into()); }
        let key = if !canonical.is_empty() { format!("canonical\u{1}{canonical}") } else { format!("source\u{1}{source}\u{1}{charge_id}") };
        let value = json!({"task_id":task_id,"grain":grain,"source_ref":text(row.get("source_ref"))});
        if attributions.get(&key).map(|v| v != &value).unwrap_or(false) { return Err(format!("conflicting charge attribution for {key}")); }
        attributions.insert(key, value);
    }
    let mut st = State { objects: BTreeMap::new(), object_keys: HashMap::new(), edges: Vec::new(), edge_keys: HashSet::new(), associations: Vec::new(), open_items: Vec::new() };
    let mut cost_rows: Vec<Value> = Vec::new();
    for (observation_index, observation) in documents.iter().enumerate() {
        let source = text(observation.get("source"));
        let observation_id = { let a = text(observation.get("source_record_id")); if a.is_empty() { let b = text(observation.get("economic_operation_id")); if b.is_empty() { text(observation.get("operation_id")) } else { b } } else { a } };
        let association_id = format!("observation-{}", observation_index + 1);
        let source_record_id = text(observation.get("source_record_id"));
        let grain = { let g = text(observation.get("grain")); if g.is_empty() { "event".to_string() } else { g } };
        let run_id = text(observation.get("run_id"));
        let mut association = json!({
            "association_id": association_id,
            "observation_id": observation_id,
            "source_record_id": if source_record_id.is_empty() { observation_id.clone() } else { source_record_id },
            "source": source,
            "grain": grain,
            "status": "unresolved",
            "request_id": Value::Null,
            "span_id": Value::Null,
            "attempt_id": Value::Null,
            "operation_id": Value::Null,
            "economic_operation_id": Value::Null,
            "task_id": Value::Null,
            "run_id": if run_id.is_empty() { Value::Null } else { Value::String(run_id) },
            "candidate_ids": []
        }).as_object().unwrap().clone();
        let mut provenance_refs: Vec<String> = Vec::new();
        let mut source_ref = text(observation.get("source_ref"));
        if source_ref.is_empty() {
            source_ref = { let sf = text(observation.get("source_file")); if !sf.is_empty() { sf } else { format!("telemetry:{source}/{}", if observation_id.is_empty(){association_id.clone()}else{observation_id.clone()}) } };
            if let Some(location) = observation.get("provenance").and_then(Value::as_object).and_then(|p| p.get("location")) { source_ref.push('#'); source_ref.push_str(&json_default(location)); }
        }
        association.insert("provenance".into(), json!({"source_ref":source_ref,"mapping_refs":[]}));
        let obs_ext_ids = observation.get("external_ids");
        let direct: Vec<usize> = direct_by_source.get(&source).map(|group| group.iter().filter(|(_, items)| items.iter().all(|(k,v)| text(obs_ext_ids.and_then(|o| o.get(k))) == *v)).map(|(idx,_)| *idx).collect()).unwrap_or_default();
        let req_external = external(observation, "request_id"); let span_external = external(observation, "span_id");
        let protocol_field = if !req_external.is_empty() { "requests" } else if !span_external.is_empty() { "spans" } else { "" };
        let protocol_external_value = if protocol_field == "requests" { req_external } else { span_external };
        let protocol_candidates: Vec<usize> = if protocol_field == "requests" { requests_index.get(&pair_key(&source, &protocol_external_value)).cloned().unwrap_or_default() } else if protocol_field == "spans" { spans_index.get(&pair_key(&source, &protocol_external_value)).cloned().unwrap_or_default() } else { Vec::new() };
        let mut current_kind = ""; let mut current_id = String::new(); let mut current_row: Option<Value> = None; let mut current_field = ""; let mut current_index = 0usize;
        if !direct.is_empty() && !protocol_field.is_empty() {
            association.insert("status".into(), json!("ambiguous"));
            let mut ids: Vec<Value> = direct.iter().map(|i| json!(mapping_ref("observations", *i, &observations_rows[*i]))).collect();
            ids.extend(protocol_candidates.iter().map(|i| json!(object_id(if protocol_field == "requests" {"Request"}else{"Span"}, if protocol_field=="requests"{&requests[*i]}else{&spans[*i]}))));
            association.insert("candidate_ids".into(), Value::Array(ids));
        } else if direct.len() > 1 {
            association.insert("status".into(), json!("ambiguous"));
            association.insert("candidate_ids".into(), Value::Array(direct.iter().map(|i| json!(mapping_ref("observations", *i, &observations_rows[*i]))).collect()));
        } else if !direct.is_empty() {
            current_index = direct[0]; current_row = Some(observations_rows[current_index].clone()); current_field = "observations";
            let direct_row = &observations_rows[current_index]; let attempt_id = text(direct_row.get("attempt_id"));
            if !attempt_id.is_empty() {
                let candidates = attempts_index.get(&attempt_id).cloned().unwrap_or_default();
                if candidates.len() == 1 {
                    current_kind = "Attempt"; current_index = candidates[0]; current_row = Some(attempts[current_index].clone()); current_field = "attempts"; current_id = attempt_id;
                    provenance_refs.push(mapping_ref("observations", direct[0], direct_row));
                } else if candidates.len() > 1 {
                    association.insert("status".into(), json!("ambiguous")); association.insert("candidate_ids".into(), json!([attempt_id]));
                }
            }
            if current_kind.is_empty() && association["status"] != "ambiguous" { association.insert("candidate_ids".into(), json!([mapping_ref("observations", direct[0], direct_row)])); }
        } else {
            if protocol_candidates.len() > 1 {
                association.insert("status".into(), json!("ambiguous"));
                association.insert("candidate_ids".into(), Value::Array(protocol_candidates.iter().map(|i| json!(object_id(if protocol_field == "requests" {"Request"}else{"Span"}, if protocol_field=="requests"{&requests[*i]}else{&spans[*i]}))).collect()));
            } else if !protocol_candidates.is_empty() {
                current_index = protocol_candidates[0]; current_field = protocol_field; current_kind = if protocol_field == "requests" {"Request"}else{"Span"}; current_id = object_id(current_kind, if protocol_field=="requests"{&requests[current_index]}else{&spans[current_index]}); current_row = Some(if protocol_field=="requests"{requests[current_index].clone()}else{spans[current_index].clone()});
            }
        }
        let mut chain: Vec<ChainItem> = Vec::new();
        if current_kind == "Request" || current_kind == "Span" {
            let row = current_row.clone().unwrap(); chain.push(ChainItem { kind: current_kind.into(), id: current_id.clone(), row: row.clone(), field: current_field.into(), index: current_index });
            let next_id = text(row.get("attempt_id")); let candidates = if next_id.is_empty() { Vec::new() } else { attempts_index.get(&next_id).cloned().unwrap_or_default() };
            if candidates.len() > 1 { association.insert("status".into(), json!("ambiguous")); association.insert("candidate_ids".into(), json!([next_id])); }
            else if candidates.is_empty() { association.insert("status".into(), json!("unresolved")); }
            else {
                current_index = candidates[0]; current_row = Some(attempts[current_index].clone()); current_field = "attempts"; current_kind = "Attempt"; current_id = next_id;
                chain.push(ChainItem { kind: current_kind.into(), id: current_id.clone(), row: current_row.clone().unwrap(), field: current_field.into(), index: current_index });
            }
        } else if current_kind == "Attempt" {
            chain.push(ChainItem { kind: current_kind.into(), id: current_id.clone(), row: current_row.unwrap(), field: current_field.into(), index: current_index });
        }
        while !chain.is_empty() && chain.last().unwrap().kind != "Task" && association["status"] != "ambiguous" {
            let last = chain.last().unwrap().clone();
            if last.kind == "Request" || last.kind == "Span" { break; }
            let (next_field, next_kind, next_id) = if last.kind == "Attempt" {
                let econ = text(last.row.get("economic_operation_id")); let op = if econ.is_empty() { text(last.row.get("operation_id")) } else { econ }; ("operations", "Operation", op)
            } else { ("tasks", "Task", text(last.row.get("task_id"))) };
            let candidates = if next_id.is_empty() { Vec::new() } else if next_kind == "Operation" { operations_index.get(&next_id).cloned().unwrap_or_default() } else { tasks_index.get(&next_id).cloned().unwrap_or_default() };
            if candidates.len() > 1 { association.insert("status".into(), json!("ambiguous")); association.insert("candidate_ids".into(), json!([next_id])); break; }
            if candidates.is_empty() { association.insert("status".into(), json!("unresolved")); break; }
            let next_index = candidates[0];
            let next_row = if next_kind == "Operation" { operations[next_index].clone() } else { tasks[next_index].clone() };
            chain.push(ChainItem { kind: next_kind.into(), id: next_id, row: next_row, field: next_field.into(), index: next_index });
        }
        if !chain.is_empty() {
            for item in &chain {
                st.add_object(&item.kind, &item.row, &item.field, item.index)?;
                association.insert(format!("{}_id", item.kind.to_lowercase()), json!(item.id));
                let reference = mapping_ref(&item.field, item.index, &item.row);
                if !provenance_refs.contains(&reference) { provenance_refs.push(reference); }
            }
            if association["status"] != "ambiguous" {
                for pair in chain.windows(2) { let l = &pair[0]; let r = &pair[1]; st.add_edge(&l.kind, &l.id, &r.kind, &r.id, &l.field, l.index, &l.row, &r.row); }
                if chain.last().unwrap().kind == "Task" {
                    association.insert("status".into(), json!("associated"));
                    let mut charge_ids = BTreeSet::new();
                    let oc = { let a = text(observation.get("charge_id")); if a.is_empty() { external(observation, "charge_id") } else { a } };
                    if !oc.is_empty() { charge_ids.insert(oc); }
                    for item in &chain { let c = text(item.row.get("charge_id")); if !c.is_empty() { charge_ids.insert(c); } }
                    let charge_id = if charge_ids.len() == 1 { charge_ids.iter().next().cloned().unwrap_or_default() } else { String::new() };
                    let financial_status = if charge_ids.len() > 1 { json!("difference") } else { Value::Null };
                    if charge_ids.len() > 1 { st.open_items.push(json!({"code":"ambiguous_charge","association_id":association_id,"charge_ids":charge_ids.iter().cloned().collect::<Vec<_>>(),"status":"open"})); }
                    let canonical = if charge_id.is_empty() { None } else { canonical_charges.get(&pair_key(&source, &charge_id)).cloned() };
                    let scoped_charge_id = if let Some(c) = &canonical { format!("canonical:{}", identity_component(c)) } else if !charge_id.is_empty() { format!("source:{}:{}", identity_component(&source), identity_component(&charge_id)) } else { String::new() };
                    let charge_key = if !charge_id.is_empty() { json!(charge_key_string(canonical.as_deref(), &source, &charge_id)) } else { Value::Null };
                    cost_rows.push(json!({"association_index":st.associations.len(),"association_id":association_id,"source":source,"task_id":association["task_id"],"grain":association["grain"],"charge_id":scoped_charge_id,"source_charge_id":if charge_id.is_empty(){Value::Null}else{json!(charge_id)},"charge_key":charge_key,"financial_status":financial_status,"observation":observation,"source_ref":source_ref}));
                }
            }
        }
        association.insert("provenance".into(), json!({"source_ref":source_ref,"mapping_refs":provenance_refs}));
        let status = association["status"].as_str().unwrap_or("unresolved").to_string();
        if status == "unresolved" || status == "ambiguous" { st.open_items.push(json!({"code":format!("{status}_association"),"association_id":association_id,"observation_id":observation_id,"candidate_ids":association["candidate_ids"],"status":"open"})); }
        st.associations.push(Value::Object(association));
    }

    cost_rows.retain(|row| { let s = text(row.get("source")); s != "ovo-eval" && s != "ovo-task-result" });
    let mut partitions: Vec<((String,String,String), Vec<usize>)> = Vec::new();
    let mut partition_positions: HashMap<String, usize> = HashMap::new();
    for i in 0..cost_rows.len() {
        let task_id = text(cost_rows[i].get("task_id")); let grain = text(cost_rows[i].get("grain")); let currency = text(cost_rows[i]["observation"].get("currency")).to_uppercase();
        let key = part_key(&task_id, &grain, &currency); let pi = *partition_positions.entry(key.clone()).or_insert_with(|| { partitions.push(((task_id.clone(), grain.clone(), currency.clone()), Vec::new())); partitions.len()-1 });
        cost_rows[i]["partition"] = json!([task_id, grain, if currency.is_empty(){Value::Null}else{json!(currency)}]);
        partitions[pi].1.push(i);
        let unknown_cost = cost_missing(cost_rows[i]["observation"].get("cost")) || cost_rows[i]["observation"].get("unknown_cost") == Some(&Value::Bool(true));
        if unknown_cost { st.open_items.push(json!({"code":"unknown_cost","association_id":text(cost_rows[i].get("association_id")),"task_id":task_id,"grain":grain,"currency":if currency.is_empty(){Value::Null}else{json!(currency)},"status":"open"})); }
        if currency.is_empty() { st.open_items.push(json!({"code":"unknown_currency","association_id":text(cost_rows[i].get("association_id")),"task_id":task_id,"grain":grain,"currency":Value::Null,"status":"open"})); }
    }
    let mut charge_groups: Vec<(String, Vec<usize>)> = Vec::new();
    let mut charge_group_positions: HashMap<String, usize> = HashMap::new();
    for (i, row) in cost_rows.iter().enumerate() {
        if !truthy(row.get("charge_key")) { continue; }
        let key = text(row.get("charge_key"));
        let pos = *charge_group_positions.entry(key.clone()).or_insert_with(|| { charge_groups.push((key.clone(), Vec::new())); charge_groups.len()-1 });
        charge_groups[pos].1.push(i);
    }
    let mut charge_findings: HashMap<String, Vec<Value>> = HashMap::new();
    let mut unallocated_charges: Vec<Value> = Vec::new();
    for (charge_key, indices) in &charge_groups {
        if indices.len() < 2 { continue; }
        let charge_id = text(cost_rows[indices[0]].get("charge_id"));
        let association_ids: Vec<Value> = indices.iter().map(|i| json!(text(cost_rows[*i].get("association_id")))).collect();
        let partition_keys = unique_partitions(&cost_rows, indices);
        let part_refs: Vec<Value> = partition_keys.iter().map(partition_ref).collect();
        let mut signatures: Vec<(Option<String>,Option<String>)> = Vec::new();
        for i in indices { let sig = signature(&cost_rows[*i]["observation"]); if !signatures.contains(&sig) { signatures.push(sig); } }
        if signatures.iter().any(|(a,c)| a.is_none() || c.is_none()) {
            let finding = json!({"code":"charge_coverage_unknown","severity":"review","id":charge_id,"charge_id":charge_id,"association_ids":association_ids,"message":"charge amount/currency coverage is unknown; no representation is suppressible"});
            for i in indices {
                if cost_rows[*i]["financial_status"].is_null() { cost_rows[*i]["financial_status"] = json!("difference"); }
                let pk = part_key(&text(cost_rows[*i].get("task_id")), &text(cost_rows[*i].get("grain")), &text(cost_rows[*i]["partition"].get(2)));
                charge_findings.entry(pk).or_default().push(finding.clone());
            }
            st.open_items.push(json!({"code":"charge_coverage_unknown","charge_id":charge_id,"association_ids":association_ids,"partitions":part_refs,"status":"open"}));
            continue;
        }
        if signatures.len() > 1 {
            let finding = json!({"code":"charge_amount_mismatch","severity":"review","id":charge_id,"charge_id":charge_id,"association_ids":association_ids,"message":"charge has conflicting amount/currency across the global identity registry"});
            for i in indices {
                if cost_rows[*i]["financial_status"].is_null() { cost_rows[*i]["financial_status"] = json!("difference"); }
                let pk = part_key(&text(cost_rows[*i].get("task_id")), &text(cost_rows[*i].get("grain")), &text(cost_rows[*i]["partition"].get(2)));
                charge_findings.entry(pk).or_default().push(finding.clone());
            }
            st.open_items.push(json!({"code":"charge_amount_mismatch","charge_id":charge_id,"association_ids":association_ids,"partitions":part_refs,"status":"open"}));
            continue;
        }
        if partition_keys.len() > 1 {
            let attribution = attributions.get(charge_key).cloned();
            let mut target: Option<(String,String,String)> = None;
            if let Some(att) = &attribution {
                let atask = text(att.get("task_id")); let agrain = text(att.get("grain"));
                let candidates: Vec<_> = partition_keys.iter().filter(|k| k.0 == atask && (agrain.is_empty() || k.1 == agrain)).collect();
                if candidates.len() == 1 { target = Some(candidates[0].clone()); }
            }
            if let Some(target) = target {
                let finding = json!({"code":"charge_attributed","severity":"review","id":charge_id,"charge_id":charge_id,"association_ids":association_ids,"message":"explicit attribution assigns this shared charge to one partition"});
                for i in indices {
                    let p = row_partition(&cost_rows[*i]);
                    if p != target { cost_rows[*i]["financial_status"] = json!("represented_by_bill"); }
                    let pk = part_key(&p.0, &p.1, &p.2); charge_findings.entry(pk).or_default().push(finding.clone());
                }
            } else {
                let (amount, currency) = signatures[0].clone();
                let finding = json!({"code":"charge_attribution_unknown","severity":"review","id":charge_id,"charge_id":charge_id,"association_ids":association_ids,"message":"shared charge has no explicit task attribution; no partition may claim it by input order"});
                for i in indices {
                    cost_rows[*i]["financial_status"] = json!("unallocated"); let p = row_partition(&cost_rows[*i]); let pk = part_key(&p.0, &p.1, &p.2); charge_findings.entry(pk).or_default().push(finding.clone());
                }
                let reason = if attribution.is_some(){"attribution does not match exactly one partition"}else{"shared charge has no explicit task attribution"};
                unallocated_charges.push(json!({"charge_id":charge_id,"amount":amount,"currency":currency,"association_ids":association_ids,"partitions":part_refs,"attribution":attribution,"reason":reason,"status":"open"}));
                st.open_items.push(json!({"code":"charge_attribution_unknown","charge_id":charge_id,"association_ids":association_ids,"partitions":part_refs,"status":"open"}));
            }
        } else if let Some(attribution) = attributions.get(charge_key) {
            if !partition_keys.iter().any(|k| k.0 == text(attribution.get("task_id"))) {
                st.open_items.push(json!({"code":"charge_attribution_unmatched","charge_id":charge_id,"association_ids":association_ids,"partitions":part_refs,"attribution":attribution,"status":"open"}));
            }
        }
    }
    let mut raw_groups: Vec<(String, Vec<usize>)> = Vec::new(); let mut raw_positions: HashMap<String,usize> = HashMap::new();
    for (i, row) in cost_rows.iter().enumerate() {
        let raw = text(row.get("source_charge_id")); if raw.is_empty() { continue; }
        let pos = *raw_positions.entry(raw.clone()).or_insert_with(|| { raw_groups.push((raw.clone(), Vec::new())); raw_groups.len()-1 }); raw_groups[pos].1.push(i);
    }
    for (_, indices) in &raw_groups {
        let sources: HashSet<String> = indices.iter().map(|i| text(cost_rows[*i].get("source"))).collect();
        let charge_keys: HashSet<String> = indices.iter().map(|i| text(cost_rows[*i].get("charge_key"))).collect();
        if sources.len() < 2 || charge_keys.len() < 2 { continue; }
        let source_charge_id = text(cost_rows[indices[0]].get("source_charge_id"));
        let association_ids: Vec<Value> = indices.iter().map(|i| json!(text(cost_rows[*i].get("association_id")))).collect();
        let partition_keys = unique_partitions(&cost_rows, indices); let part_refs: Vec<Value> = partition_keys.iter().map(partition_ref).collect();
        let mut charge_ids: Vec<String> = indices.iter().map(|i| text(cost_rows[*i].get("charge_id"))).collect(); charge_ids.sort(); charge_ids.dedup();
        st.open_items.push(json!({"code":"cross_source_charge_collision","source_charge_id":source_charge_id,"charge_ids":charge_ids,"association_ids":association_ids,"partitions":part_refs,"status":"open"}));
        for i in indices {
            let cid = text(cost_rows[*i].get("charge_id")); let p = row_partition(&cost_rows[*i]); let pk = part_key(&p.0, &p.1, &p.2);
            charge_findings.entry(pk).or_default().push(json!({"code":"cross_source_charge_collision","severity":"review","id":cid,"charge_id":cid,"source_charge_id":source_charge_id,"association_ids":association_ids,"message":"same source-local charge ID occurs in multiple sources without one explicit canonical mapping"}));
        }
    }
    let period = mappings_obj.get("period").cloned().filter(|p| !truthy(Some(p)) == false).unwrap_or_else(|| json!({"start":"unknown","end":"unknown"}));
    if !period.is_object() || text(period.get("start")).is_empty() || text(period.get("end")).is_empty() { return Err("identity mapping period requires explicit start/end".into()); }
    let outcomes = field_rows(mappings_obj, "outcomes")?;
    let mut outcomes_by_task: HashMap<String, Vec<Value>> = HashMap::new();
    for row in outcomes { outcomes_by_task.entry(text(row.get("task_id"))).or_default().push(row); }
    let mut task_by_id: HashMap<String, Value> = HashMap::new();
    for row in tasks { task_by_id.insert(text(row.get("task_id")), row.clone()); }
    let mut economics_inputs = Vec::new();
    for (key, indices) in &partitions {
        let task_id = key.0.clone(); let grain = key.1.clone(); let currency = key.2.clone();
        let mut usage = Vec::new(); let mut runs: Vec<Value> = Vec::new(); let mut run_positions: HashMap<String,usize> = HashMap::new();
        for i in indices {
            let cr = &cost_rows[*i]; let assoc_idx = cr["association_index"].as_u64().unwrap() as usize; let association = &mut st.associations[assoc_idx];
            let op = text(association.get("operation_id"));
            if !op.is_empty() && text(association.get("economic_operation_id")).is_empty() { association["economic_operation_id"] = json!(op); }
            let observation = &cr["observation"];
            let run_a = text(observation.get("run_id")); let run_b = text(association.get("run_id")); let run_id = if !run_a.is_empty() { run_a } else if !run_b.is_empty() { run_b } else { text(association.get("attempt_id")) };
            let run_row = json!({"run_id":run_id,"task_id":task_id,"attempt_id":association["attempt_id"]});
            if let Some(pos) = run_positions.get(&run_id) { runs[*pos] = run_row; } else { run_positions.insert(run_id.clone(), runs.len()); runs.push(run_row); }
            let mut usage_row = json!({"usage_id":association["association_id"],"run_id":run_id,"financialized":true,"cost":observation.get("cost").cloned().unwrap_or(Value::Null),"currency":if currency.is_empty(){"".into()}else{currency.clone()},"source_ref":text(cr.get("source_ref")),"charge_id":text(cr.get("charge_id")),"grain":grain});
            if truthy(cr.get("financial_status")) { usage_row["financial_status"] = cr["financial_status"].clone(); }
            usage.push(usage_row);
        }
        let task = task_by_id.get(&task_id).cloned().ok_or_else(|| format!("missing task mapping {task_id}"))?;
        let case = json!({"schema_version":"1.0","case_id":format!("telemetry:{task_id}:{grain}:{}",if currency.is_empty(){"UNKNOWN".into()}else{currency.clone()}),"currency":if currency.is_empty(){"UNKNOWN".into()}else{currency.clone()},"period":period,"tasks":[task],"runs":runs,"usage":usage,"cost_items":[],"outcomes":outcomes_by_task.get(&task_id).cloned().unwrap_or_default()});
        let pk = part_key(&task_id, &grain, &currency);
        economics_inputs.push(json!({"task_id":task_id,"grain":grain,"currency":if currency.is_empty(){Value::Null}else{json!(currency)},"case":case,"charge_findings":charge_findings.get(&pk).cloned().unwrap_or_default()}));
    }
    let count_status = |status: &str| st.associations.iter().filter(|row| row["status"] == status).count();
    let mut objects = Map::new(); for kind in ["Request","Span","Attempt","Operation","Task"] { objects.insert(kind.into(), json!(st.objects.get(kind).cloned().unwrap_or_default())); }
    Ok(json!({"objects":Value::Object(objects),"edges":st.edges,"associations":st.associations,"open_items":st.open_items,"unallocated_charges":unallocated_charges,"economics_inputs":economics_inputs,"counts":{"observations":documents.len(),"associated":count_status("associated"),"unresolved":count_status("unresolved"),"ambiguous":count_status("ambiguous")},"boundary":BOUNDARY}))
}

fn row_partition(row: &Value) -> (String,String,String) {
    let p = &row["partition"]; (text(p.get(0)), text(p.get(1)), text(p.get(2)))
}

fn unique_partitions(cost_rows: &[Value], indices: &[usize]) -> Vec<(String,String,String)> {
    let mut out = Vec::new();
    for i in indices { let p = row_partition(&cost_rows[*i]); if !out.contains(&p) { out.push(p); } }
    out
}
