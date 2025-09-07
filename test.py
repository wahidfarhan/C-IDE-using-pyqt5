import sys
import os
import subprocess
import shutil
from PyQt5.QtWidgets import QToolButton
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget, QMessageBox,
    QShortcut, QTreeView, QFileSystemModel, QMenu, QAction, QFileDialog, QSplitter,
    QInputDialog, QTabWidget, QHBoxLayout
)
from PyQt5.Qsci import QsciScintilla, QsciLexerCPP, QsciAPIs
from PyQt5.QtGui import QFont, QColor, QKeySequence
from PyQt5.QtCore import Qt, QDir

from PyQt5.QtWidgets import QTextEdit
from PyQt5.QtCore import QThread, pyqtSignal

class CompileThread(QThread):
    finished = pyqtSignal(int, str)  # returncode, stderr
    def __init__(self, file_path, exe_file):
        super().__init__()
        self.file_path = file_path
        self.exe_file = exe_file

    def run(self):
        compile_cmd = ["gcc", self.file_path, "-o", self.exe_file]
        process = subprocess.run(compile_cmd, capture_output=True, text=True)
        self.finished.emit(process.returncode, process.stderr)
# ----------------- File Explorer -----------------
def create_file_explorer(parent, on_file_open_callback):
    model = QFileSystemModel()
    model.setRootPath(QDir.currentPath())
    model.setNameFilters(["*.c", "*.cpp", "*.h"])
    model.setNameFilterDisables(False)

    tree = QTreeView(parent)
    tree.setModel(model)
    tree.setRootIndex(model.index(QDir.currentPath()))
    tree.setColumnWidth(0, 250)
    tree.header().hide()
    tree.setColumnHidden(1, True)
    tree.setColumnHidden(2, True)
    tree.setColumnHidden(3, True)

    # Double-click to open
    def on_double_click(index):
        file_path = model.filePath(index)
        if os.path.isfile(file_path):
            on_file_open_callback(file_path)

    tree.doubleClicked.connect(on_double_click)

    # Context menu
    def show_context_menu(position):
        index = tree.indexAt(position)
        menu = QMenu()
        new_file_action = menu.addAction("New File")
        new_folder_action = menu.addAction("New Folder")

        file_path = model.filePath(index)
        if index.isValid():
            rename_action = menu.addAction("Rename")
            delete_action = menu.addAction("Delete")

        action = menu.exec_(tree.viewport().mapToGlobal(position))
        if not action:
            return

        base_path = model.filePath(tree.rootIndex()) if not index.isValid() else os.path.dirname(file_path)

        try:
            if action == new_file_action:
                name, ok = QInputDialog.getText(tree, "New File", "Enter file name:")
                if ok and name:
                    open(os.path.join(base_path, name), 'w').close()
                    model.refresh()
            elif action == new_folder_action:
                name, ok = QInputDialog.getText(tree, "New Folder", "Enter folder name:")
                if ok and name:
                    os.makedirs(os.path.join(base_path, name), exist_ok=True)
                    model.refresh()
            elif index.isValid() and action.text() == "Rename":
                name, ok = QInputDialog.getText(tree, "Rename", "Enter new name:", text=os.path.basename(file_path))
                if ok and name and name != os.path.basename(file_path):
                    os.rename(file_path, os.path.join(os.path.dirname(file_path), name))
                    model.refresh()
            elif index.isValid() and action.text() == "Delete":
                confirm = QMessageBox.question(tree, "Delete",
                                               f"Are you sure you want to delete '{os.path.basename(file_path)}'?",
                                               QMessageBox.Yes | QMessageBox.No)
                if confirm == QMessageBox.Yes:
                    if os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                    else:
                        os.remove(file_path)
                    model.refresh()
        except Exception as e:
            QMessageBox.critical(tree, "Error", str(e))

    tree.setContextMenuPolicy(Qt.CustomContextMenu)
    tree.customContextMenuRequested.connect(show_context_menu)
    return tree


# ----------------- Editor -----------------
class MyEditor(QsciScintilla):
    def __init__(self):
        super().__init__()
        self.setLexer(QsciLexerCPP())
        self.setAutoIndent(True)
        self.bracket_pairs = {'(': ')', '[': ']', '"': '"', "'": "'"}
        self.file_path = None
        self.error_marker = self.markerDefine(QsciScintilla.Background, 1)
        self.setMarkerBackgroundColor(QColor("#FF5555"), 1)  # red highlight

    def highlight_error_line(self, line_number, message=""):
        # Remove old markers
        self.markerDeleteAll(1)
        if line_number > 0:
            self.markerAdd(line_number - 1, 1)  # 0-based index
            self.setCursorPosition(line_number - 1, 0)
            self.ensureLineVisible(line_number - 1)

            # Optional: show tooltip on that line
            self.annotationSetText(line_number - 1, message)
            self.annotationSetStyle(line_number - 1, 1)  # 1 is the default style
        self.SendScintilla(self.SCI_ANNOTATIONSETVISIBLE, 1)  # show annotations
        self.annotation_styles = {}
        self.annotation_styles[1] = self.SendScintilla(self.SCI_STYLESETFORE, 1)  # optional: red tex
    def keyPressEvent(self, event):
        key = event.text()
        cursor_line, cursor_index = self.getCursorPosition()
        line_text = self.text(cursor_line)
        indent = len(line_text) - len(line_text.lstrip(' '))

        if key == '{':
            super().keyPressEvent(event)
            self.insert('\n' + ' ' * (indent + 4) + '\n' + ' ' * indent + '}')
            self.setCursorPosition(cursor_line + 1, indent + 4)
        elif key in self.bracket_pairs:
            closing = self.bracket_pairs[key]
            super().keyPressEvent(event)
            self.insert(closing)
            self.setCursorPosition(cursor_line, cursor_index + 1)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            super().keyPressEvent(event)
            new_line, _ = self.getCursorPosition()
            prev_line_text = self.text(new_line - 1)
            current_indent = len(prev_line_text) - len(prev_line_text.lstrip(' '))
            self.insert(' ' * current_indent)
        else:
            super().keyPressEvent(event)


# ----------------- Main IDE -----------------
class CCodeIDE(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("C Code IDE - ByteCoders30")
        self.setGeometry(200, 200, 1400, 700)

        # Tabs for multiple files
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.file_paths = {}
        # ---------------- Menu Bar ----------------
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("File")
        # ... baki actions ...

        # Add subtle bottom border
        menu_bar.setStyleSheet("""
            QMenuBar {
                background-color: #2d2d2d;
                color: #ffffff;
                border-bottom: 1px solid #555555;  /* subtle bottom border */
            }
            QMenuBar::item {
                background-color: #2d2d2d;
                color: #ffffff;
            }
            QMenuBar::item:selected {
                background-color: #3e3e3e;
            }
        """)

        # Open Directory
        open_dir_action = QAction("Open Directory", self)
        open_dir_action.triggered.connect(self.open_directory)
        file_menu.addAction(open_dir_action)
        toolbar = self.addToolBar("Run")

        # Save button
        save_btn = QToolButton()
        save_btn.setIcon(QIcon("saver.png"))
        save_btn.setText("Save")
        save_btn.setStyleSheet("""
            QToolButton {
                background-color: #4CAF50;  /* Green */
                color: white;
                border-radius: 5px;
                padding: 5px 15px;
                font-weight: bold;
            }
            QToolButton:hover {
                background-color: #45a049;  /* Slightly darker green on hover */
            }
        """)
        save_btn.clicked.connect(self.save_file)  # connect directly
        toolbar.addWidget(save_btn)

        # Run button
        run_btn = QToolButton()
        run_btn.setIcon(QIcon("r.png"))
        run_btn.setText("Run")
        run_btn.setStyleSheet("""
            QToolButton {
                background-color: #2196F3;  /* Blue */
                color: white;
                border-radius: 5px;
                padding: 5px 15px;
                font-weight: bold;
            }
            QToolButton:hover {
                background-color: #0b7dda;  /* Darker blue on hover */
            }
        """)
        run_btn.clicked.connect(self.run_current_editor)
        toolbar.addWidget(run_btn)

        # Optional: toolbar styling
        toolbar.setStyleSheet("""
            QToolBar {
                border: 2px solid #555;   /* border thickness and color */
                border-radius: 5px;       /* rounded corners */
                background-color: #222;   /* optional: dark background */
            }
            QToolButton {
                padding: 5px;             /* optional: spacing inside buttons */
            }
        """)
        open_file_action = QAction("Open File", self)
        open_file_action.triggered.connect(self.open_file_dialog)
        file_menu.addAction(open_file_action)

        file_menu.addSeparator()

        # Exit
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Add + button as corner widget
        self.plus_btn = QPushButton("+")
        self.plus_btn.setFixedSize(25, 25)
        self.plus_btn.setStyleSheet("""
            QPushButton {
                font-weight: bold; 
                font-size: 18px;
                background-color: #2d2d2d; 
                color: #ffffff; 
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #3e3e3e;
            }
        """)
        self.plus_btn.clicked.connect(self.new_tab)
        self.tabs.setCornerWidget(self.plus_btn, Qt.TopRightCorner)

        # Change tab background colors
        self.tabs.setStyleSheet("""
        QTabBar::tab {
            background: #2d2d2d;   
            color: #ffffff;        
            padding: 5px;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
        }
        QTabBar::tab:selected {
            background: #007acc;   
            color: #ffffff;
        }
        QTabBar::tab:!selected {
            background: #3e3e3e;   
            color: #d4d4d4;
        }
        QTabWidget::pane {
            border-top: 2px solid #007acc;  
        }
        """)

        # File explorer
        file_explorer = create_file_explorer(self, self.open_file_in_tab)

        # Splitter
        splitter = QSplitter()
        splitter.addWidget(file_explorer)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 3)
        self.setCentralWidget(splitter)
        file_explorer.setMinimumWidth(200)  # explorer won't go below 200px
                # editor won't go below 400px
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console = QTextEdit()
        font = QFont("Consolas", 20)  # Font: Consolas, size: 12 (bigger)
        self.console.setFont(font)
        self.console.setStyleSheet("""
                           QTextEdit {
                               background-color: #111;
                               color: #eee;
                               font-family: Consolas, monospace;
                               font-size: 20px;
                               border-top: 2px solid #007acc;
                           }
                       """)

        # Vertical splitter: top(editors+explorer), bottom(console)
        main_splitter = QSplitter(Qt.Vertical)
        main_splitter.addWidget(splitter)  # existing file explorer + tabs
        main_splitter.addWidget(self.console)
        main_splitter.setStretchFactor(0, 4)
        main_splitter.setStretchFactor(1, 1)
        self.setCentralWidget(main_splitter)
# Optional: set initial splitter sizes
        splitter.setSizes([250, 600])  # initial widths in pixels
        # First empty tab
        self.new_tab()

    def open_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Directory", QDir.currentPath())
        if dir_path:
            # Get the file explorer from the splitter hierarchy
            top_splitter = self.centralWidget().widget(0)  # horizontal splitter
            file_explorer = top_splitter.widget(0)  # first widget: file explorer
            file_explorer.setRootIndex(file_explorer.model().index(dir_path))

    def open_file_dialog(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Open File", "", "C/C++ Files (*.c *.cpp *.h)")
        if file_path:
            self.open_file_in_tab(file_path)

    def run_current_editor(self):
        current_widget = self.tabs.currentWidget()
        if not current_widget:
            return
        editor = current_widget.layout().itemAt(0).widget()
        self.run_code(editor)
    def create_editor(self):
        editor = MyEditor()
        font = QFont("Consolas", 12)
        editor.setFont(font)
        editor.setUtf8(True)

        lexer = QsciLexerCPP()
        lexer.setDefaultFont(font)
        lexer.setDefaultPaper(QColor("#252525"))
        lexer.setDefaultColor(QColor("#d4d4d4"))
        editor.setLexer(lexer)
        editor.setMinimumWidth(400)

        # Auto-completion
        api = QsciAPIs(lexer)
        for word in [
            "int", "float", "double", "char", "void", "long", "short", "unsigned", "signed", "bool",
            "if", "else", "switch", "case", "default", "for", "while", "do", "break", "continue", "return", "goto",
            "const", "static", "volatile", "register", "sizeof", "typedef", "struct", "union", "enum",
            "include", "define", "ifdef", "ifndef", "endif", "pragma",
            "printf", "scanf", "gets", "puts", "fgets", "fputs", "malloc", "free", "exit", "main"
        ]:
            api.add(word)
        api.prepare()
        editor.setAutoCompletionSource(QsciScintilla.AcsAll)
        editor.setAutoCompletionThreshold(1)
        editor.setAutoCompletionCaseSensitivity(False)
        editor.setIndentationGuides(True)  # Enable indentation guide lines
        editor.setIndentationWidth(4)  # Set width of one indent level
        editor.setTabWidth(4)  # Tab width
        editor.setAutoIndent(True)
        editor.setCaretLineVisible(True)
        editor.setCaretLineBackgroundColor(QColor("#2d2d2d"))  # Slightly darker than editor bg
        editor.setIndentationGuides(True)

        editor.setAutoCompletionReplaceWord(True)
        editor.setAutoCompletionUseSingle(True)
        editor.setAutoCompletionFillupsEnabled(True)
        editor.setFrameStyle(0)  # No frame
        editor.setMarginLineNumbers(0, False)
        # Line numbers

        editor.setMarginType(1, QsciScintilla.NumberMargin)
        editor.setMarginWidth(1, "0000")
        editor.setMarginsForegroundColor(QColor("#858585"))
        editor.setMarginsBackgroundColor(QColor("#3B3B3D"))
        editor.setCaretForegroundColor(QColor("#ffffff"))
        lexer.setColor(QColor("#569cd6"), 5)
        lexer.setColor(QColor("#9cdcfe"), 1)
        lexer.setColor(QColor("#4ec9b0"), 2)
        lexer.setColor(QColor("#e6e604"), 10)

        # Strings
        lexer.setColor(QColor("#2dbe39"), 6)
        lexer.setColor(QColor("#23c138"), 7)
        lexer.setColor(QColor("#b963b2"), 9)

        # Comments
        lexer.setColor(QColor("#63765a"), 3)
        lexer.setColor(QColor("#6a9955"), 2)

        # Scrollbars
        editor.verticalScrollBar().setStyleSheet("""
QScrollBar:vertical {background: #1e1e1e; width: 12px;}
QScrollBar::handle:vertical {background: #858585; min-height:20px; border-radius:6px;}
QScrollBar::handle:vertical:hover {background: #888;}
""")
        editor.horizontalScrollBar().setStyleSheet("""
QScrollBar:horizontal {background: #1e1e1e; height: 12px;}
QScrollBar::handle:horizontal {background: #858585; min-width: 20px; border-radius:6px;}
QScrollBar::handle:horizontal:hover {background: #888;}
""")

        return editor

    def new_tab(self):
        editor = self.create_editor()
        container = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(editor)

        # Buttons


        container.setLayout(layout)
        self.tabs.addTab(container, "Untitled")
        self.tabs.setCurrentWidget(container)

    def close_tab(self, index):
        widget = self.tabs.widget(index)
        editor = widget.layout().itemAt(0).widget()
        if editor in self.file_paths:
            del self.file_paths[editor]
        self.tabs.removeTab(index)

    def open_file_in_tab(self, file_path):
        # Check if file already open
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            editor = widget.layout().itemAt(0).widget()
            if self.file_paths.get(editor, "") == file_path:
                self.tabs.setCurrentIndex(i)
                return

        editor = self.create_editor()
        try:
            with open(file_path, "r") as f:
                editor.setText(f.read())
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            return

        container = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(editor)


        container.setLayout(layout)
        self.tabs.addTab(container, os.path.basename(file_path))
        self.tabs.setCurrentWidget(container)
        self.file_paths[editor] = file_path

    def save_file(self, editor, force_dialog=False):
        file_path = self.file_paths.get(editor, None)

        # Show Save As dialog only if file has no path or forced
        if not file_path or force_dialog:
            file_path, _ = QFileDialog.getSaveFileName(
                self, "Save File", "", "C/C++ Files (*.c *.cpp *.h)"
            )
            if not file_path:  # user cancelled
                return False
            self.file_paths[editor] = file_path
            self.tabs.setTabText(self.tabs.currentIndex(), os.path.basename(file_path))

        try:
            with open(self.file_paths[editor], "w") as f:
                f.write(editor.text())
            return True
        except Exception as e:
            self.console.append(f"[Save Error] {str(e)}")
            return False

    def run_code(self, editor):
        if not self.save_file(editor):
            self.console.append("[Error] Could not save file. Run cancelled.")
            return

        file_path = self.file_paths.get(editor, None)
        if not file_path:
            self.console.append("[Error] File not saved. Cannot run.")
            return

        self.console.clear()
        exe_file = os.path.splitext(file_path)[0] + (".exe" if os.name == "nt" else "")

        # Run compiler in separate thread
        self.compile_thread = CompileThread(file_path, exe_file)
        self.compile_thread.finished.connect(lambda rc, err: self.after_compile(rc, err, editor, exe_file))
        self.compile_thread.start()

    def after_compile(self, returncode, stderr, editor, exe_file):
        if returncode != 0:
            self.console.append("=== Compilation Error ===\n")
            self.console.append(stderr)
            # Highlight first error
            for line in stderr.splitlines():
                parts = line.split(":")
                if len(parts) >= 3 and os.path.basename(self.file_paths[editor]) in parts[0]:
                    try:
                        line_number = int(parts[1])
                        error_msg = ":".join(parts[2:]).strip()
                        editor.highlight_error_line(line_number, error_msg)
                        break
                    except:
                        pass
            return

        # Run the compiled exe without blocking UI
        if os.name == "nt":
            os.system(f"start cmd /k {exe_file}")
        else:
            os.system(f"x-terminal-emulator -e './{exe_file}'")


# ----------------- Main -----------------
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet("""
QMainWindow {background-color: #1e1e1e; color: #d4d4d4;}
QWidget {background-color: #1e1e1e; color: #d4d4d4;}
QPushButton {background-color: #2d2d2d; color: #ffffff; border:1px solid #3e3e3e; padding:5px; border-radius:5px;}
QPushButton:hover {background-color: #3e3e3e;}
QPushButton:pressed {background-color: #555555;}
QMessageBox {background-color: #252526; color:#d4d4d4;}
QTreeView {background-color: #1e1e1e; color:#d4d4d4; border:none;}
QSplitter::handle {background-color: #3e3e3e;}
""")
    window = CCodeIDE()
    window.show()
    sys.exit(app.exec_())
