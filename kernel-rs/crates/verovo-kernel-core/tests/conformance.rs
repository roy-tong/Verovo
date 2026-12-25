use serde_json::Value;
use std::path::PathBuf;

#[test]
fn all_python_vectors_match_canonical_json() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../conformance/vectors.jsonl");
    let text = std::fs::read_to_string(path).unwrap();
    let mut count = 0;
    for line in text.lines().filter(|line| !line.trim().is_empty()) {
        let vector: Value = serde_json::from_str(line).unwrap();
        let actual = verovo_kernel_core::identity_chains(&vector["input"]).unwrap();
        assert_eq!(verovo_kernel_core::canonical_json(&actual), vector["canonical"].as_str().unwrap(), "vector {}", vector["id"]);
        count += 1;
    }
    assert!(count >= 120, "expected at least 120 vectors, got {count}");
}

#[test]
fn rust_decimal_rounding_is_exact() {
    assert_eq!(verovo_kernel_core::round_decimal_string("1.234", 2).unwrap(), "1.23");
    assert_eq!(verovo_kernel_core::round_decimal_string("2.555", 2).unwrap(), "2.56");
    assert_eq!(verovo_kernel_core::round_decimal_string("0.1", 3).unwrap(), "0.1");
}
