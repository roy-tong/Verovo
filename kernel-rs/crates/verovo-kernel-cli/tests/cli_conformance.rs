use std::io::Write;
use std::process::{Command, Stdio};

#[test]
fn cli_matches_recorded_vector() {
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../conformance/vectors.jsonl");
    let first = std::fs::read_to_string(path).unwrap().lines().next().unwrap().to_string();
    let vector: serde_json::Value = serde_json::from_str(&first).unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_verovo-kernel"))
        .arg("identity-chains")
        .stdin(Stdio::piped()).stdout(Stdio::piped())
        .spawn().unwrap();
    child.stdin.as_mut().unwrap().write_all(verovo_kernel_core::canonical_json(&vector["input"]).as_bytes()).unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    assert_eq!(String::from_utf8(output.stdout).unwrap().trim(), vector["canonical"].as_str().unwrap());
}
