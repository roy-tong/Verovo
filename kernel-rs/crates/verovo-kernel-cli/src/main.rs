use std::io::{self, Read};
use std::process::ExitCode;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let operation = args.first().map(String::as_str).unwrap_or("");
    if matches!(operation, "--version" | "-V" | "version") {
        println!("{}", verovo_kernel_core::VERSION);
        return ExitCode::SUCCESS;
    }
    let mut raw = String::new();
    if io::stdin().read_to_string(&mut raw).is_err() {
        println!("{}", serde_json::json!({"code": "IO_ERROR", "message": "stdin read failed"}));
        return ExitCode::from(2);
    }
    let input: serde_json::Value = match serde_json::from_str(&raw) {
        Ok(value) => value,
        Err(error) => {
            println!("{}", serde_json::json!({"code": "INVALID_JSON", "message": error.to_string()}));
            return ExitCode::from(2);
        }
    };
    match verovo_kernel_core::execute(operation, &input) {
        Ok(value) => {
            println!("{}", verovo_kernel_core::canonical_json(&value));
            ExitCode::SUCCESS
        }
        Err(message) => {
            println!("{}", serde_json::json!({"code": "KERNEL_ERROR", "message": message}));
            ExitCode::from(1)
        }
    }
}
