//! Хост-тул: собирает kernel (x86_64-unknown-none), делает BIOS-образ
//! крейтом `bootloader` 0.11 и запускает QEMU.
//! Режимы: `run` (интерактивно), `smoke` (headless-проверка для CI/отчёта).

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf()
}

fn run_cmd(program: &str, args: &[&str]) -> bool {
    let status = Command::new(program)
        .args(args)
        .current_dir(root())
        .status()
        .unwrap_or_else(|e| panic!("failed to run {program}: {e}"));
    status.success()
}

fn build_image() -> PathBuf {
    assert!(
        run_cmd(
            "cargo",
            &["build", "-p", "kernel", "--target", "x86_64-unknown-none"]
        ),
        "kernel build failed"
    );
    let kernel = root().join("target/x86_64-unknown-none/debug/kernel");
    let image = root().join("target/bios.img");
    bootloader::BiosBoot::new(&kernel)
        .create_disk_image(&image)
        .expect("failed to create BIOS disk image");
    println!("image: {}", image.display());
    image
}

fn qemu_cmd(image: &Path) -> Command {
    let mut cmd = Command::new("qemu-system-x86_64");
    cmd.current_dir(root())
        .arg("-drive")
        .arg(format!("format=raw,file={}", image.display()))
        .arg("-device")
        .arg("isa-debug-exit,iobase=0xf4,iosize=0x04");
    cmd
}

fn main() {
    let mode = std::env::args().nth(1).unwrap_or_else(|| "run".to_string());
    let image = build_image();

    match mode.as_str() {
        "run" => {
            let mut cmd = qemu_cmd(&image);
            cmd.arg("-serial").arg("mon:stdio");
            let status = cmd.status().expect("failed to start QEMU");
            std::process::exit(status.code().unwrap_or(2));
        }
        "smoke" => {
            let log = root().join("target/serial.log");
            let _ = std::fs::remove_file(&log);
            let mut cmd = qemu_cmd(&image);
            cmd.arg("-display")
                .arg("none")
                .arg("-serial")
                .arg(format!("file:{}", log.display()))
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null());
            let mut child = cmd.spawn().expect("failed to start QEMU");
            std::thread::sleep(Duration::from_secs(6));
            let _ = child.kill();
            let _ = child.wait();

            let log_text = std::fs::read_to_string(&log).unwrap_or_default();
            println!("--- serial.log ---\n{log_text}");
            let expected = [
                "MTUCI OS booted",
                "GDT and IDT loaded",
                "Hardware interrupts initialized",
                "Heap mapped",
                "Keyboard task ready",
            ];
            let missing: Vec<_> = expected
                .iter()
                .filter(|e| !log_text.contains(**e))
                .collect();
            if missing.is_empty() {
                println!("SMOKE OK");
            } else {
                eprintln!("SMOKE FAILED, missing: {:?}", missing);
                std::process::exit(1);
            }
        }
        _ => {
            eprintln!("usage: tools [run|smoke]");
            std::process::exit(2);
        }
    }
}
