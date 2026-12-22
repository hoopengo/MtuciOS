# -*- coding: utf-8 -*-
"""Генератор отчёта по проекту (docx). Запуск: python3 scripts/make_report.py
Требуется пакет python-docx (pip install python-docx).
Перед сдачей заполнить на титульном листе: группу, ФИО студента, преподавателя.

Номера страниц в «Содержании» берутся из docs/.toc_pages.json. Обновить их
после правок текста: python3 scripts/make_report.py --toc
(нужен LibreOffice: отчёт собирается, конвертируется в PDF, страницы
заголовков находятся в PDF и подставляются в содержание).
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import (
    WD_ALIGN_PARAGRAPH,
    WD_LINE_SPACING,
    WD_TAB_ALIGNMENT,
    WD_TAB_LEADER,
)
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Cm, Mm, Pt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "Отчёт_ОС_Rust.docx"
PAGES_FILE = ROOT / "docs" / ".toc_pages.json"
PAGES = (
    json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
)
TABLE_NO = 0

doc = Document()

# --- страница A4 и базовый стиль ---
sec = doc.sections[0]
sec.page_width, sec.page_height = Mm(210), Mm(297)
sec.top_margin = sec.bottom_margin = Cm(2)
sec.left_margin = Cm(3)
sec.right_margin = Cm(1.5)

normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(14)
normal.paragraph_format.line_spacing = 1.5
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

for name, size in [("Heading 1", 16), ("Heading 2", 15)]:
    st = doc.styles[name]
    st.font.name = "Times New Roman"
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = None
    st.paragraph_format.space_before = Pt(12)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.line_spacing = 1.0
    st.paragraph_format.keep_with_next = True


def para(text="", bold=False, italic=False, align=None, size=None, spacing=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    if spacing is not None:
        p.paragraph_format.line_spacing = spacing
    if text:
        r = p.add_run(text)
        r.bold = bold
        r.italic = italic
        if size:
            r.font.size = Pt(size)
    return p


def shade(paragraph, fill="F2F2F2"):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")
    pPr.append(shd)


def mono(paragraph, text, size=9):
    """Моноширинный фрагмент: Courier New есть и в Windows, и в macOS."""
    r = paragraph.add_run(text)
    r.font.size = Pt(size)
    r.font.name = "Courier New"
    fonts = r._r.get_or_add_rPr().get_or_add_rFonts()
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), "Courier New")
    return r


def code(text):
    lines = []
    for line in text.strip("\n").split("\n"):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.left_indent = Cm(0.5)
        mono(p, line if line else " ")
        shade(p)
        lines.append(p)
    # блок кода не разрывается между страницами (кроме случая, когда он больше страницы)
    for p in lines[:-1]:
        p.paragraph_format.keep_with_next = True
    para("", size=6, spacing=1.0)


def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.add_run(text)
    return p


def caption(text):
    p = para(text, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=12, spacing=1.0)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(10)


def picture(path, caption_text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Cm(15))
    caption(caption_text)


def table(headers, rows, caption=None, widths=None):
    global TABLE_NO
    if caption:
        TABLE_NO += 1
        c = para(f"Таблица {TABLE_NO} — {caption}", spacing=1.0, size=12)
        c.paragraph_format.space_before = Pt(10)
        c.paragraph_format.space_after = Pt(4)
        c.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    try:
        t.style = "Table Grid"
    except KeyError:
        pass
    # шапка повторяется, если таблица переходит на следующую страницу
    trPr = t.rows[0]._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:tblHeader"))

    def cell_text(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT):
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(text)
        r.bold = bold
        r.font.size = Pt(12)

    for i, h in enumerate(headers):
        cell_text(t.rows[0].cells[i], h, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cell_text(cells[i], val)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    para("", size=6, spacing=1.0)
    return t


# ===================== Титульный лист =====================
C = WD_ALIGN_PARAGRAPH.CENTER


def page_numbers():
    """Номер страницы внизу по центру; на титульном листе не печатается."""
    sec.different_first_page_header_footer = True
    p = sec.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for el in (begin, instr, end):
        run._r.append(el)
    run.font.size = Pt(12)
    run.font.name = "Times New Roman"


page_numbers()


def tline(text="", size=12, bold=False, indent=None, align=C, spacing=1.0):
    """Строка титульного листа: размеры и интервалы заданы явно,
    чтобы стиль Normal (14 pt, 1.5) их не менял."""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = spacing
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    p.alignment = align
    if indent is not None:
        pf.left_indent = Cm(indent)
    # высота пустой строки = размер шрифта знака абзаца
    rpr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size * 2)))
    rpr.append(sz)
    p._p.get_or_add_pPr().append(rpr)
    if text:
        r = p.add_run(text)
        r.bold = bold
        r.font.name = "Times New Roman"
        r.font.size = Pt(size)
    return p


# шапка — как в бланке кафедры
for text in [
    "Министерство цифрового развития, связи и массовых коммуникаций",
    "Российской Федерации",
    "Ордена Трудового Красного Знамени федеральное государственное "
    "бюджетное образовательное учреждение высшего образования",
    "«Московский технический университет связи и информатики»",
]:
    tline(text, bold=True)
tline("_" * 61, size=14, bold=True)
tline("Кафедра Системного программирования")

for _ in range(9):
    tline()

for text in [
    "ЛАБОРАТОРНАЯ (ПРАКТИЧЕСКАЯ) РАБОТА № ____",
    "по дисциплине",
    "ОПЕРАЦИОННЫЕ СИСТЕМЫ",
    "на тему:",
    "«Разработка минимального ядра операционной системы x86_64 на языке Rust»",
]:
    tline(text, size=14)

for _ in range(6):
    tline()

for text in [
    "Выполнил:",
    "студент Морковкин Алексей Дмитриевич",
    "",
    "группа БПИ2403",
    "",
    "Проверил:",
    "Алексанян Диана Ашотовна, Ассистент",
    "",
    "Оценка_________________________",
    "",
    "Дата _______________",
]:
    tline(text, indent=8.75, align=WD_ALIGN_PARAGRAPH.LEFT, spacing=1.2)

for _ in range(6):
    tline()

tline("Москва 2026")
doc.add_page_break()

# ===================== Содержание =====================
# (уровень, заголовок) — заголовки должны совпадать с текстом разделов дословно:
# по ним скрипт ищет номера страниц в PDF
TOC_ITEMS = [
    (1, "1 Введение"),
    (1, "2 Среда разработки и инструменты"),
    (1, "3 Архитектура проекта"),
    (1, "4 Этапы разработки по руководству «Writing an OS in Rust»"),
    (2, "4.1 Freestanding-ядро и минимальное загружаемое ядро"),
    (2, "4.2 VGA text mode"),
    (2, "4.3 Testing: вывод в serial-порт"),
    (2, "4.4 Исключения CPU: GDT, TSS и IDT"),
    (2, "4.5 Аппаратные прерывания: PIC 8259, таймер и клавиатура"),
    (2, "4.6 Страничная организация памяти (paging)"),
    (2, "4.7 Куча и аллокаторы"),
    (2, "4.8 Async/Await: кооперативная многозадачность"),
    (1, "5 Проверка результата"),
    (1, "6 Особенности реализации на актуальных версиях библиотек"),
    (1, "7 Заключение"),
    (1, "Список использованных источников"),
    (1, "Приложение А. Структура проекта и команды запуска"),
]

doc.add_heading("Содержание", level=1)
for level, title in TOC_ITEMS:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = 1.0
    pf.space_after = Pt(4)
    if level == 2:
        pf.left_indent = Cm(1.0)
    pf.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    p.add_run(title)
    if title in PAGES:
        p.add_run(f"\t{PAGES[title]}")
doc.add_page_break()

# ===================== 1 Введение =====================
doc.add_heading("1 Введение", level=1)
para(
    "Цель проекта — разработать собственную минимальную операционную систему "
    "для архитектуры x86_64 на языке Rust, строго следуя руководству "
    "«Writing an OS in Rust» (os.phil-opp.com) Филиппа Опперманна. "
    "Каждый реализованный в ядре механизм соответствует одному из постов "
    "руководства; дополнительная функциональность сверх руководства "
    "в проект не вводится."
)
para("Для достижения цели решаются следующие задачи:")
for t in [
    "создать freestanding-ядро на Rust без стандартной библиотеки (no_std), загружаемое внешним bootloader;",
    "реализовать вывод текста через VGA text mode с собственными print!/println!;",
    "настроить сегменты (GDT, TSS) и таблицу дескрипторов прерываний (IDT), обработать исключения CPU;",
    "подключить контроллер прерываний PIC 8259 и обработать прерывания таймера и клавиатуры;",
    "реализовать работу с виртуальной памятью: трансляцию адресов и выделение физических фреймов по карте памяти загрузчика;",
    "организовать кучу и глобальный аллокатор, после чего становятся доступны Box, String и Vec из alloc;",
    "добавить кооперативную многозадачность на async/await с задачей печати клавиш.",
]:
    bullet(t)
para(
    "Итогом работы является загружаемый образ диска (BIOS), запускаемый "
    "в эмуляторе QEMU, в котором все перечисленные подсистемы инициализируются "
    "при загрузке, а ввод с клавиатуры отображается на экране."
)

doc.add_heading("2 Среда разработки и инструменты", level=1)
para(
    "Ядро пишется на Rust в режиме no_std: стандартная библиотека недоступна, "
    "поэтому используются только core и alloc. Для обработки прерываний "
    "требуется экспериментальный ABI x86-interrupt, поэтому проект собирается "
    "компилятором nightly (канал и компоненты зафиксированы в файле "
    "rust-toolchain.toml и подтягиваются автоматически). Перечень компонентов "
    "и их назначение приведены в таблице 1."
)
table(
    ["Компонент", "Назначение в проекте"],
    [
        [
            "Rust (nightly), таргет x86_64-unknown-none",
            "компиляция ядра без ОС и без стандартной библиотеки",
        ],
        [
            "bootloader 0.11 (bootloader_api)",
            "загрузка ядра, карта памяти и BootInfo, offset-mapping физической памяти",
        ],
        ["bootloader 0.11 (хост-утилита tools)", "создание BIOS-образа диска bios.img"],
        ["x86_64 0.15", "GDT/TSS, IDT, сегментные регистры, страницы и фреймы"],
        ["pic8259 0.11", "пара контроллеров прерываний 8259 (ChainedPics)"],
        [
            "pc-keyboard 0.7",
            "декодирование scancode в символы (ScancodeSet1, раскладка US)",
        ],
        ["linked_list_allocator 0.10", "глобальный аллокатор кучи"],
        [
            "spinning_top, lazy_static (spin_no_std)",
            "spin-блокировки для статических структур ядра",
        ],
        ["QEMU (qemu-system-x86_64)", "эмулятор для запуска и отладки образа"],
    ],
    caption="Компоненты и их назначение в проекте",
    widths=[7.0, 9.5],
)
para(
    "Загрузка выполняется только по BIOS (упрощённый путь, как в руководстве); "
    "образ создаётся хост-утилитой tools, которая собирает ядро, формирует "
    "bios.img и запускает QEMU (команды make run / make smoke)."
)

doc.add_heading("3 Архитектура проекта", level=1)
para(
    "Проект состоит из двух крейтов в одном workspace: ядро kernel "
    "(no_std, таргет x86_64-unknown-none) и хост-утилита tools, "
    "которая не входит в образ ОС и служит только для сборки образа "
    "и запуска эмулятора. Точка входа ядра получает от bootloader "
    "структуру BootInfo с картой физической памяти и смещением "
    "offset-mapping. Инициализация выполняется строго в порядке постов "
    "руководства, что видно по kernel/src/main.rs:"
)
for t in [
    "инициализация serial-порта и VGA (включая переключение в текстовый режим, раздел 6);",
    "загрузка GDT и TSS, загрузка IDT, проверка breakpoint-исключения;",
    "инициализация PIC 8259 и разрешение прерываний;",
    "построение OffsetPageTable по CR3, выделение фреймов для кучи, инициализация аллокатора, проверка Box/String/Vec;",
    "запуск SimpleExecutor с async-задачей печати клавиш.",
]:
    bullet(t)
para(
    "Прерывания таймера и клавиатуры обрабатываются обработчиками из IDT; "
    "клавиатурный обработчик кладёт scancode в кольцевую очередь и будит "
    "задачу через сохранённый Waker. Страничные таблицы, созданные "
    "bootloader, ядро не пересоздаёт, а дополняет собственными "
    "отображениями (куча) через OffsetPageTable."
)
code(
    """kernel/src/main.rs          точка входа, порядок инициализации
kernel/src/serial.rs        COM1 0x3F8 (16550 UART)
kernel/src/vga_buffer.rs    VGA text mode, режим 3
kernel/src/vga_font.rs      шрифт 8x16
kernel/src/gdt.rs           GDT, TSS, IST-стек double fault
kernel/src/interrupts.rs    IDT, исключения, PIC, таймер, клавиатура
kernel/src/memory/          OffsetPageTable, frame allocator, heap
kernel/src/allocator.rs     глобальный аллокатор (linked list)
kernel/src/task/            SimpleExecutor, async-клавиатура
tools/src/main.rs           сборка образа и запуск QEMU"""
)

# ===================== 4 Этапы =====================
doc.add_heading("4 Этапы разработки по руководству «Writing an OS in Rust»", level=1)

doc.add_heading("4.1 Freestanding-ядро и минимальное загружаемое ядро", level=2)
para(
    "Первые посты руководства посвящены созданию исполняемого файла, "
    "не зависящего от операционной системы: атрибуты no_std и no_main, "
    "свой panic handler и глобальный аллокатор исключён на этом этапе. "
    "Минимальное ядро подключается к bootloader, открывает путь "
    "bootloader → точка входа ядра; bootloader.switch_to_kernel передаёт "
    "ядру BootInfo. В проекте точка входа объявлена макросом entry_point! "
    "с конфигурацией, включающей offset-mapping физической памяти "
    "(подробнее — раздел 6):"
)
code(
    """static BOOTLOADER_CONFIG: BootloaderConfig = {
    let mut config = BootloaderConfig::new_default();
    config.mappings.physical_memory =
        Some(Mapping::FixedAddress(0xffff_8000_0000_0000));
    config.kernel_stack_size = 100 * 1024;
    config
};
entry_point!(kernel_main, config = &BOOTLOADER_CONFIG);"""
)
para(
    "Проверка: при загрузке ядро печатает «MTUCI OS booted» "
    "(serial-порт и экран), panic handler выводит сообщение и останавливает "
    "ядро в цикле hlt вместо перезагрузки."
)

doc.add_heading("4.2 VGA text mode", level=2)
para(
    "Пост «VGA Text Mode» реализует безопасный интерфейс к видеопамяти "
    "текстового режима: буфер 80×25 по физическому адресу 0xb8000, "
    "где каждая ячейка — символ и байт атрибутов (цвет символа и фона). "
    "В проекте Writer хранит позицию курсора и текущий цвет, обрабатывает "
    "\\n, \\r и backspace, выполняет прокрутку экрана при переполнении, "
    "а запись в видеопамять идёт через write_volatile. Доступ к Writer "
    "защищён spin-блокировкой, макросы print!/println! отключают "
    "прерывания на время печати, чтобы вывод из обработчиков не перемешивался."
)
para(
    "В актуальном bootloader видеопамять доступна не по адресу 0xb8000 "
    "напрямую, а через offset-mapping: базовый адрес вычисляется как "
    "physical_memory_offset + 0xb8000 и устанавливается первым действием "
    "ядра. Дополнительно ядро возвращает VGA в текстовый режим 3 "
    "(см. раздел 6), иначе QEMU показывал бы графический буфер bootloader."
)

doc.add_heading("4.3 Testing: вывод в serial-порт", level=2)
para(
    "Глава Testing вводит вывод отладки в последовательный порт. "
    "В проекте реализован минимальный драйвер 16550 UART (порт COM1, 0x3F8): "
    "инициализация делителя частоты, режим 8n1, FIFO и ожидание готовности "
    "передатчика по биту регистра состояния. Через serial_println! ядро "
    "дублирует ключевые события инициализации в serial-лог QEMU; именно "
    "этот лог проверяется headless-командой make smoke, что заменяет "
    "внешний тестовый раннер при ручной проверке."
)

doc.add_heading("4.4 Исключения CPU: GDT, TSS и IDT", level=2)
para(
    "Посты «CPU Exceptions» и «Double Faults» настраивают таблицу "
    "дескрипторов прерываний и глобальную таблицу дескрипторов. "
    "В GDT добавляются сегменты кода и данных ядра и системный сегмент TSS; "
    "сегментные регистры CS, SS, DS перезагружаются, TSS загружается. "
    "В TSS для double fault выделяется отдельный стек через Interrupt "
    "Stack Table: даже при повреждённом обычном стеке обработчик "
    "double fault получит валидный стек и сможет вывести диагностику."
)
para(
    "В IDT регистрируются обработчики breakpoint, page fault и double fault, "
    "а также векторы PIC (раздел 4.5). Обработчик page fault печатает "
    "адрес доступа из регистра CR2, код ошибки и фрейм стека. Проверка "
    "выполняется уже при загрузке: инструкция int3 вызывает breakpoint, "
    "обработчик печатает адрес, и выполнение продолжается (рис. 1)."
)
code(
    """idt.breakpoint.set_handler_fn(breakpoint_handler);
idt.double_fault
    .set_handler_fn(double_fault_handler)
    .set_stack_index(DOUBLE_FAULT_IST_INDEX);
idt.page_fault.set_handler_fn(page_fault_handler);
idt[InterruptIndex::Timer.as_u8()].set_handler_fn(timer_interrupt_handler);
idt[InterruptIndex::Keyboard.as_u8()].set_handler_fn(keyboard_interrupt_handler);"""
)

doc.add_heading("4.5 Аппаратные прерывания: PIC 8259, таймер и клавиатура", level=2)
para(
    "Пост «Hardware Interrupts» подключает программируемый контроллер "
    "прерываний 8259. Так как векторы 0x20–0x2F у PIC совпадали бы "
    "с процессорными исключениями, оба чипа переназначаются на базы "
    "32 (PIC1) и 40 (PIC2). Таймер IRQ0 увеличивает счётчик тиков "
    "(период PIT в QEMU — около 18.2 Гц), клавиатура IRQ1 читает scancode "
    "из порта 0x60, кладёт его в очередь и посылает подтверждение "
    "прерывания (EOI) контроллеру. Вектор клавиатуры — PIC_1_OFFSET + 1 "
    "(IRQ1); регистрация обработчика не на тот вектор приводит к пустой "
    "записи IDT и эскалации в double fault, что было выявлено при отладке."
)
para(
    "Очередь scancode — кольцевой буфер на 256 байт без аллокаций "
    "в обработчике прерывания; из неё задача клавиатуры (раздел 4.8) "
    "забирает байты и декодирует их крейтом pc-keyboard в Unicode-символы."
)

doc.add_heading("4.6 Страничная организация памяти (paging)", level=2)
para(
    "Посты «Introduction to Paging» и «Paging Implementation» объясняют "
    "многоуровневые таблицы страниц x86_64 и реализуют отображение "
    "OffsetPageTable: таблицы страниц доступны через offset-mapping "
    "физической памяти, который предоставляет bootloader. Ядро читает "
    "указатель на таблицу L4 из регистра CR3 и оборачивает его "
    "в OffsetPageTable."
)
para(
    "Физические фреймы выделяет BootInfoFrameAllocator: он проходит "
    "регионы карты памяти из BootInfo, выбирает только регионы типа "
    "Usable, выравнивает начало региона до границы 4 КиБ и выдаёт "
    "каждый фрейм ровно один раз (фрейм 0 не выделяется). При загрузке "
    "ядро выводит объём пригодной памяти (121 МиБ при стандартных "
    "настройках QEMU) и проверяет трансляцию адреса кучи через "
    "только что построенные таблицы страниц."
)

doc.add_heading("4.7 Куча и аллокаторы", level=2)
para(
    "Пост «Heap Allocation» вводит кучу: диапазон страниц отображается "
    "через Mapper (присутствующие, записываемые страницы), и память "
    "передаётся глобальному аллокатору. В проекте используется дизайн "
    "из поста «Allocator Designs» — linked list allocator "
    "(крейт linked_list_allocator): освобождённые блоки образуют "
    "свободный список внутри кучи. После инициализации аллокатора "
    "доступны типы alloc — Box, String, Vec, что ядро демонстрирует "
    "при загрузке (рис. 1). Куча занимает 100 КиБ по виртуальному "
    "адресу 0x4444_4444_0000; отображение страниц кучи выполняет "
    "init_heap в kernel/src/memory/mod.rs:"
)
code(
    """for page in page_range {
    let frame = frame_allocator.allocate_frame()
        .ok_or(MapToError::FrameAllocationFailed)?;
    let flags = PageTableFlags::PRESENT | PageTableFlags::WRITABLE;
    unsafe { mapper.map_to(page, frame, flags, frame_allocator)?.ignore(); }
}
ALLOCATOR.lock().init(HEAP_START as *mut u8, HEAP_SIZE);"""
)

doc.add_heading("4.8 Async/Await: кооперативная многозадачность", level=2)
para(
    "Финальный пост серии добавляет кооперативную многозадачность "
    "средствами async/await. В проекте реализован SimpleExecutor: "
    "единственная задача опрашивается только после сигнала wake(), "
    "между опросами процессор останавливается в hlt. Объект Wake хранит "
    "атомарный флаг пробуждения; обработчик клавиатуры вызывает "
    "Waker::wake(), задача просыпается, приобретает очередной scancode "
    "из очереди и печатает декодированный символ — поведение задачи "
    "print_keypresses из блога (рис. 2)."
)
code(
    """if let Some(DecodedKey::Unicode(character)) = keyboard.process_keyevent(event) {
    print!("{}", character);
}"""
)
para(
    "Future чтения scancode (ScancodeReader) возвращает Poll::Pending, "
    "если очередь пуста, предварительно сохранив Waker в статике. "
    "Таким образом ожидание ввода не расходует процессор: ядро "
    "находится в hlt до прерывания клавиатуры или таймера."
)

# ===================== 5 Проверка =====================
doc.add_heading("5 Проверка результата", level=1)
para(
    "Проверка выполнена двумя способами. Команда make smoke собирает "
    "ядро и образ, запускает QEMU без графического окна (-display none) "
    "и сверяет serial-лог с ожидаемыми строками инициализации; успешный "
    "запуск завершается строкой SMOKE OK:"
)
code(
    """MTUCI OS booted. Memory regions: 10
GDT and IDT loaded
EXCEPTION::BREAKPOINT at VirtAddr(0x10000010b3d)
Hardware interrupts initialized
Usable RAM: 121 MiB
Heap mapped at 0x444444440000
Keyboard task ready"""
)
para(
    "Интерактивная проверка (make run) подтверждает работу на экране: "
    "на рис. 1 виден порядок инициализации и обработка breakpoint, "
    "на рис. 2 — печать введённых символов «hello rust» задачей "
    "клавиатуры. Адреса в логе зависят от разметки кадра другой "
    "сборкой и не являются контрольными значениями."
)
picture(
    ROOT / "docs" / "screenshot-boot.png",
    "Рисунок 1 — Загрузка ядра: VGA, GDT/IDT, breakpoint, прерывания, paging и куча",
)
picture(
    ROOT / "docs" / "screenshot-keyboard.png",
    "Рисунок 2 — Async-задача клавиатуры печатает введённые символы",
)

# ===================== 6 Особенности =====================
doc.add_heading("6 Особенности реализации на актуальных версиях библиотек", level=1)
para(
    "Текст руководства написан под прежние выпуски крейтов "
    "(bootloader 0.9 и инструмент bootimage); в проекте используются "
    "актуальные версии, поэтому ряд механизмов загрузки и отображения "
    "реализован иначе на уровне API, но с той же функциональностью:"
)
for t in [
    "Образ диска создаёт хост-утилита tools вызовом BiosBoot::create_disk_image из крейта bootloader 0.11, а не внешний bootimage;",
    "offset-mapping физической памяти запрашивается в конфиге bootloader и используется для доступа к таблицам страниц и видеопамяти (см. раздел 4.1);",
    "экземпляр OffsetPageTable в x86_64 0.15 строится от &mut PageTable и VirtAddr смещения, а не от фрейма CR3 (API изменился);",
    "записи IDT для аппаратных векторов берутся индексацией по u8 (idt[33] — IRQ1 клавиатуры), подтверждение прерывания в pic8259 0.11 называется notify_end_of_interrupt;",
    "pc-keyboard 0.7 возвращает из add_byte Result<Option<KeyEvent>>, а тип нажатия называется KeyState::Down; раскладка задаётся структурой Us104Key;",
    "для классического BIOS-режима VGA переводится в текстовый режим программно: отключается Bochs DISPI (порты 0x1CE/0x1CF), регистры VGA заполняются таблицей режима 3 из SeaBIOS VGABIOS, шрифт 8x16 загружается в плоскость 2 со страйдом глифов 32 байта (процедура stdvga_load_font), после чего запись в текстовый буфер видна на экране QEMU.",
]:
    bullet(t)
para(
    "Эти адаптации не добавляют новую функциональность, а только "
    "обеспечивают работу тех же механизмов руководства на современных "
    "версиях библиотек и эмулятора."
)

doc.add_heading("7 Заключение", level=1)
para(
    "В ходе работы разработана минимальная операционная система x86_64 "
    "на Rust, реализующая все этапы руководства «Writing an OS in Rust»: "
    "загрузку freestanding-ядра, текстовый вывод VGA, вывод в serial-порт, "
    "сегменты и исключения CPU с отдельным стеком для double fault, "
    "аппаратные прерывания PIC с таймером и клавиатурой, страничную "
    "организацию памяти с выделением фреймов по карте загрузчика, "
    "кучу с linked-list аллокатором и кооперативную многозадачность "
    "на async/await. Ядро загружается в QEMU из BIOS-образа, "
    "инициализирует подсистемы в порядке постов руководства "
    "и отображает ввод с клавиатуры."
)
para(
    "Практический вывод: механизмы ОС при этом связаны в одну цепочку — "
    "без корректных GDT/IDT и offset-mapping невозможны ни прерывания, "
    "ни работа со страницами, а аллокатор кучи и исполнитель задач "
    "становятся доступны только после инициализации предыдущих слоёв. "
    "Работа показала также, что API экосистемы rust-osdev активно "
    "эволюционирует, и при переносе старых руководств ключевую роль "
    "играет проверка сигнатур актуальных версий крейтов."
)

doc.add_page_break()
doc.add_heading("Список использованных источников", level=1)
for i, t in enumerate(
    [
        "Oppermann P. Writing an OS in Rust. — os.phil-opp.com. URL: https://os.phil-opp.com/ (дата обращения: 14.12.2026).",
        "rust-osdev. bootloader: An experimental x86_64 bootloader. — GitHub. URL: https://github.com/rust-osdev/bootloader.",
        "rust-osdev. x86_64 crate: support for x86_64 specific instructions, registers, and structures. — docs.rs.",
        "OSDev Wiki. VGA Hardware; PS/2 Keyboard. — wiki.osdev.org.",
        "SeaBIOS VGABIOS: stdvgamodes.c, stdvga.c (таблица видеорежимов и загрузка шрифта). — GitHub, проект qemu/seabios.",
        "Intel Corporation. Intel 64 and IA-32 Architectures Software Developer’s Manual (главы о сегментации, пейджинге и прерываниях).",
    ],
    1,
):
    para(f"{i}. {t}", spacing=1.0)

doc.add_page_break()
doc.add_heading("Приложение А. Структура проекта и команды запуска", level=1)
para("Команды запуска (из корня проекта):")
code(
    """make run      # QEMU с графическим окном: печатаем на клавиатуре
make smoke    # headless-проверка serial-лога, ожидается SMOKE OK
make build    # только сборка ядра для x86_64-unknown-none"""
)
para("Соответствие файлов ядра этапам руководства приведено в таблице 2.")
table(
    ["Файл", "Содержание"],
    [
        ["kernel/src/main.rs", "точка входа, порядок инициализации"],
        ["kernel/src/serial.rs", "COM1 0x3F8, драйвер 16550 UART"],
        ["kernel/src/vga_buffer.rs, vga_font.rs", "VGA text mode, режим 3, шрифт 8x16"],
        ["kernel/src/gdt.rs", "GDT, TSS, IST-стек double fault"],
        ["kernel/src/interrupts.rs", "IDT, исключения, PIC, таймер, клавиатура IRQ"],
        ["kernel/src/memory/", "OffsetPageTable, frame allocator, инициализация кучи"],
        ["kernel/src/allocator.rs", "глобальный linked-list аллокатор"],
        ["kernel/src/task/", "SimpleExecutor, Waker, async-клавиатура"],
        ["tools/src/main.rs", "сборка BIOS-образа и запуск QEMU"],
    ],
    caption="Соответствие файлов ядра этапам руководства",
    widths=[7.0, 9.5],
)

doc.save(str(OUT))
print("written:", OUT, OUT.stat().st_size, "bytes")


def compute_toc_pages():
    """PDF → {заголовок: номер страницы}; нужен LibreOffice (soffice) и Ghostscript."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [
                    "soffice",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    tmp,
                    str(OUT),
                ],
                check=True,
                capture_output=True,
                timeout=180,
            )
            pdf = next(Path(tmp).glob("*.pdf"))
            subprocess.run(
                [
                    "gs",
                    "-q",
                    "-sDEVICE=txtwrite",
                    "-o",
                    str(Path(tmp) / "p_%d.txt"),
                    str(pdf),
                ],
                check=True,
                capture_output=True,
                timeout=180,
            )
            found = {}
            files = sorted(
                Path(tmp).glob("p_*.txt"), key=lambda f: int(f.stem.split("_")[1])
            )
            for f in files:
                n = int(f.stem.split("_")[1])
                if n <= 2:  # титульный лист и само содержание — пропускаем
                    continue
                text = re.sub(
                    r"\s+", "", f.read_text(encoding="utf-8", errors="ignore")
                )
                for _, title in TOC_ITEMS:
                    if title not in found and re.sub(r"\s+", "", title) in text:
                        found[title] = n
            return found
    except Exception as e:  # нет LibreOffice/gs — остаются прежние номера
        print("TOC: номера страниц не обновлены:", e)
        return {}


# пересчёт содержания: собрать → найти страницы в PDF → собрать заново с номерами
if "--toc" in sys.argv and not os.environ.get("REPORT_TOC_PASS"):
    fresh = compute_toc_pages()
    if fresh:
        PAGES_FILE.write_text(
            json.dumps(fresh, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        print("TOC:", ", ".join(f"{t} → {p}" for t, p in fresh.items()), flush=True)
        os.environ["REPORT_TOC_PASS"] = "1"
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
