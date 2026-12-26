mod associate;

use rust_decimal::Decimal;
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

pub fn canonical_json(value: &Value) -> String {
    match value {
        Value::Null => "null".into(),
        Value::Bool(v) => v.to_string(),
        Value::Number(n) => n.to_string(),
        Value::String(s) => serde_json::to_string(s).unwrap_or_else(|_| "\"\"".into()),
        Value::Array(items) => format!("[{}]", items.iter().map(canonical_json).collect::<Vec<_>>().join(",")),
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            let parts = keys.into_iter().map(|key| format!("{}:{}", canonical_json(&Value::String(key.clone())), canonical_json(&map[key.as_str()]))).collect::<Vec<_>>();
            format!("{{{}}}", parts.join(","))
        }
    }
}

fn text(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(s)) => s.trim().to_string(),
        Some(Value::Bool(true)) => "True".into(),
        Some(Value::Bool(false)) => "False".into(),
        Some(Value::Number(n)) => n.to_string(),
        _ => String::new(),
    }
}

fn external(row: &Value, field: &str) -> String {
    let direct = text(row.get(field));
    if !direct.is_empty() {
        return direct;
    }
    text(row.get("external_ids").and_then(|v| v.get(field)))
}

fn object_id(kind: &str, row: &Value) -> String {
    match kind {
        "Request" => {
            let id = text(row.get("id"));
            if id.is_empty() { text(row.get("request_id")) } else { id }
        }
        "Span" => {
            let id = text(row.get("id"));
            if id.is_empty() { text(row.get("span_id")) } else { id }
        }
        "Attempt" => {
            let id = text(row.get("attempt_id"));
            if id.is_empty() { text(row.get("id")) } else { id }
        }
        "Operation" => {
            let econ = text(row.get("economic_operation_id"));
            let op = if econ.is_empty() { text(row.get("operation_id")) } else { econ };
            if op.is_empty() { text(row.get("id")) } else { op }
        }
        _ => {
            let id = text(row.get("task_id"));
            if id.is_empty() { text(row.get("id")) } else { id }
        }
    }
}

fn index_rows(rows: &[Value], key: impl Fn(&Value) -> String) -> BTreeMap<String, Vec<usize>> {
    let mut out: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for (i, row) in rows.iter().enumerate() {
        out.entry(key(row)).or_default().push(i);
    }
    out
}

pub fn identity_chains(input: &Value) -> Result<Value, String> {
    let docs = input.get("documents").and_then(Value::as_array).ok_or("documents must be an array")?;
    let mappings = input.get("mappings").and_then(Value::as_object).ok_or("mappings must be an object")?;
    let field_rows = |name: &str| -> Result<Vec<Value>, String> {
        match mappings.get(name) {
            None => Ok(Vec::new()),
            Some(Value::Array(rows)) => Ok(rows.clone()),
            _ => Err(format!("identity mapping {name} must be an array of objects")),
        }
    };
    let requests = field_rows("requests")?;
    let spans = field_rows("spans")?;
    let attempts = field_rows("attempts")?;
    let operations = field_rows("operations")?;
    let tasks = field_rows("tasks")?;
    let requests_idx = index_rows(&requests, |row| format!("{}\u{1}{}", text(row.get("source")), external(row, "request_id")));
    let spans_idx = index_rows(&spans, |row| format!("{}\u{1}{}", text(row.get("source")), external(row, "span_id")));
    let attempts_idx = index_rows(&attempts, |row| text(row.get("attempt_id")));
    let ops_idx = index_rows(&operations, |row| {
        let econ = text(row.get("economic_operation_id"));
        if econ.is_empty() { text(row.get("operation_id")) } else { econ }
    });
    let tasks_idx = index_rows(&tasks, |row| text(row.get("task_id")));

    let mut associations = Vec::new();
    for (index, observation) in docs.iter().enumerate() {
        let source = text(observation.get("source"));
        let req_external = external(observation, "request_id");
        let (field, external_value, pool, idx_map, kind): (&str, String, &[Value], &BTreeMap<String, Vec<usize>>, &str) = if !req_external.is_empty() {
            ("request_id", req_external, &requests, &requests_idx, "Request")
        } else {
            let span_external = external(observation, "span_id");
            if !span_external.is_empty() {
                ("span_id", span_external, &spans, &spans_idx, "Span")
            } else {
                ("", String::new(), &requests, &requests_idx, "Request")
            }
        };
        let mut chain: Vec<Value> = Vec::new();
        let mut candidate_ids: Vec<String> = Vec::new();
        let mut status = "associated";
        let mut reason = String::new();

        if field.is_empty() {
            status = "unresolved";
            reason = "missing_external_id".into();
        } else {
            let lookup_key = format!("{}\u{1}{}", source, external_value);
            let first_matches = idx_map.get(&lookup_key).cloned().unwrap_or_default();
            if first_matches.len() != 1 {
                status = if first_matches.is_empty() { "unresolved" } else { "ambiguous" };
                reason = format!("{}{}", kind.to_lowercase(), if first_matches.is_empty() { "_not_found" } else { "_ambiguous" });
                for row_index in &first_matches { candidate_ids.push(object_id(kind, &pool[*row_index])); }
            } else {
                let row_index = first_matches[0];
                chain.push(json!({"kind": kind, "id": object_id(kind, &pool[row_index]), "index": row_index}));
                let next_attempt = text(pool[row_index].get("attempt_id"));
                let attempt_matches = if next_attempt.is_empty() { Vec::new() } else { attempts_idx.get(&next_attempt).cloned().unwrap_or_default() };
                if attempt_matches.len() != 1 {
                    status = if attempt_matches.is_empty() { "unresolved" } else { "ambiguous" };
                    reason = if attempt_matches.is_empty() { "attempt_not_found".into() } else { "attempt_ambiguous".into() };
                    for row_i in &attempt_matches { candidate_ids.push(object_id("Attempt", &attempts[*row_i])); }
                } else {
                    let attempt_i = attempt_matches[0];
                    chain.push(json!({"kind": "Attempt", "id": next_attempt, "index": attempt_i}));
                    let econ = text(attempts[attempt_i].get("economic_operation_id"));
                    let next_op = if econ.is_empty() { text(attempts[attempt_i].get("operation_id")) } else { econ };
                    let op_matches = if next_op.is_empty() { Vec::new() } else { ops_idx.get(&next_op).cloned().unwrap_or_default() };
                    if op_matches.len() != 1 {
                        status = if op_matches.is_empty() { "unresolved" } else { "ambiguous" };
                        reason = if op_matches.is_empty() { "operation_not_found".into() } else { "operation_ambiguous".into() };
                        for row_i in &op_matches { candidate_ids.push(object_id("Operation", &operations[*row_i])); }
                    } else {
                        let op_i = op_matches[0];
                        chain.push(json!({"kind": "Operation", "id": next_op, "index": op_i}));
                        let next_task = text(operations[op_i].get("task_id"));
                        let task_matches = if next_task.is_empty() { Vec::new() } else { tasks_idx.get(&next_task).cloned().unwrap_or_default() };
                        if task_matches.len() != 1 {
                            status = if task_matches.is_empty() { "unresolved" } else { "ambiguous" };
                            reason = if task_matches.is_empty() { "task_not_found".into() } else { "task_ambiguous".into() };
                            for row_i in &task_matches { candidate_ids.push(object_id("Task", &tasks[*row_i])); }
                        } else {
                            let task_i = task_matches[0];
                            chain.push(json!({"kind": "Task", "id": next_task, "index": task_i}));
                        }
                    }
                }
            }
        }
        associations.push(json!({
            "index": index, "status": status, "reason": reason, "source": source,
            "field": field, "external_id": external_value, "chain": chain, "candidate_ids": candidate_ids,
        }));
    }
    let count_status = |name: &str| associations.iter().filter(|row| row["status"] == name).count();
    Ok(json!({
        "associations": associations,
        "counts": {
            "observations": docs.len(), "associated": count_status("associated"),
            "unresolved": count_status("unresolved"), "ambiguous": count_status("ambiguous"),
        }
    }))
}

pub fn round_decimal_string(amount: &str, scale: u32) -> Result<String, String> {
    let value: Decimal = amount.parse().map_err(|_| format!("invalid decimal: {amount}"))?;
    Ok(value.round_dp(scale).normalize().to_string())
}

pub fn execute(operation: &str, input: &Value) -> Result<Value, String> {
    match operation {
        "identity-chains" => identity_chains(input),
        "associate-pre-economics" => associate::associate_pre_economics(input),
        "decimal-round" => {
            let amount = input.get("amount").and_then(Value::as_str).ok_or("amount string required")?;
            let scale = input.get("scale").and_then(Value::as_u64).unwrap_or(2) as u32;
            Ok(json!({"value": round_decimal_string(amount, scale)?}))
        }
        _ => Err(format!("unknown operation: {operation}")),
    }
}
