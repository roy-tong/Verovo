#[test]
fn cargo_version_matches_python_package() {
    let root = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..");
    let init = std::fs::read_to_string(root.join("healthcheck/verovo_healthcheck/__init__.py")).unwrap();
    let version_line = init.lines().find(|line| line.starts_with("__version__")).unwrap();
    let python_version = version_line.split('"').nth(1).unwrap();
    assert_eq!(verovo_kernel_core::VERSION, python_version);
}
