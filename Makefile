.PHONY: run smoke build clean

## Запуск в QEMU с окном (печатаем в оболочку ОС)
run:
	cargo run -p tools -- run

## Headless-проверка: загрузка в QEMU без окна, проверка serial-лога
smoke:
	cargo run -p tools -- smoke

build:
	cargo build -p kernel --target x86_64-unknown-none

clean:
	cargo clean
