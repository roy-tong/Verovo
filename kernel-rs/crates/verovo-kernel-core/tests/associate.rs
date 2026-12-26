use serde_json::Value;

#[test]
fn all_associate_vectors_match_python() {
    let raw = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../conformance/associate-vectors.json")).unwrap();
    let vectors: Vec<Value> = serde_json::from_str(&raw).unwrap();
    assert_eq!(245, vectors.len());
    for vector in vectors {
        let input = serde_json::json!({"documents": vector["documents"], "mappings": vector["mappings"]});
        let actual = verovo_kernel_core::execute("associate-pre-economics", &input).unwrap();
        assert_eq!(vector["expected"]["objects"], actual["objects"], "{}", vector["id"]);
        assert_eq!(vector["expected"]["edges"], actual["edges"], "{}", vector["id"]);
        assert_eq!(vector["expected"]["associations"], actual["associations"], "{}", vector["id"]);
        assert_eq!(vector["expected"]["open_items"], actual["open_items"], "{}", vector["id"]);
        assert_eq!(vector["expected"]["unallocated_charges"], actual["unallocated_charges"], "{}", vector["id"]);
        assert_eq!(vector["expected"]["counts"], actual["counts"], "{}", vector["id"]);
    }
}
