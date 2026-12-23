"""应用主题：暖灰工作面 + 深青顶栏 + 琥珀强调色，全部用 Qt Style Sheets。"""

from __future__ import annotations


APP_STYLESHEET = r"""
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 10pt;
    color: #22313D;
}
QWidget {
    background: transparent;
}
QMainWindow, QWidget#appRoot {
    background: #EEF2F3;
}
QWidget#bodyArea {
    background: #EEF2F3;
}
QToolTip {
    background-color: #172C35;
    color: #F5F8F9;
    border: none;
    border-radius: 5px;
    padding: 6px 9px;
    font-size: 9pt;
}
QMenu {
    background: #FFFFFF;
    border: 1px solid #D8E1E7;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 20px 7px 14px;
    border-radius: 5px;
}
QMenu::item:selected {
    background: #E8F1F1;
    color: #16525A;
}

/* --------------------------------------------------------------- 顶栏 */
QFrame#appHeader {
    background: #142D36;
    border: none;
}
QLabel#headerTitle {
    color: #F8FAFB;
    font-size: 15.5pt;
    font-weight: 700;
    letter-spacing: 0.2px;
}
QLabel#headerSubtitle {
    color: #A8C0C5;
    font-size: 8.6pt;
}
QLabel#headerPill {
    color: #C9E7DF;
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(183, 228, 217, 0.28);
    border-radius: 13px;
    padding: 5px 12px;
    font-size: 8.8pt;
}
QPushButton#headerGhostButton {
    color: #E7F0F1;
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(223, 238, 240, 0.24);
    border-radius: 8px;
    padding: 7px 13px;
    font-weight: 600;
}
QPushButton#headerGhostButton:hover {
    background: rgba(255, 255, 255, 0.13);
    border-color: rgba(255, 255, 255, 0.42);
}
QPushButton#headerGhostButton:pressed {
    background: rgba(255, 255, 255, 0.18);
}
QPushButton#headerAccentButton {
    color: #203039;
    background: #F4B860;
    border: 1px solid #F4B860;
    border-radius: 8px;
    padding: 7px 15px;
    font-weight: 700;
}
QPushButton#headerAccentButton:hover {
    background: #F8C77A;
    border-color: #F8C77A;
}
QPushButton#headerAccentButton:pressed {
    background: #E5A64E;
}

/* --------------------------------------------------------------- 通用输入与按钮 */
QLineEdit, QComboBox, QSpinBox {
    background: #FBFCFD;
    border: 1px solid #D6E0E6;
    border-radius: 8px;
    padding: 6px 10px;
    color: #22313D;
    selection-background-color: #277681;
    selection-color: #FFFFFF;
}
QSpinBox {
    padding: 4px 4px 4px 8px;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {
    border-color: #B6C8D1;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #2A7B84;
    background: #FFFFFF;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background: #F0F3F5;
    color: #9AA7B3;
    border-color: #E1E7EB;
}
QLineEdit::placeholder {
    color: #9EADB9;
}
QComboBox {
    padding-right: 22px;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #D6E0E6;
    selection-background-color: #E3F0F0;
    selection-color: #174C54;
    outline: 0;
    padding: 4px;
}
QComboBox QAbstractItemView::item {
    min-height: 28px;
    padding: 3px 8px;
}
QComboBox#versionCombo {
    padding: 5px 20px 5px 9px;
    font-weight: 600;
    color: #1D4F57;
}
QComboBox#versionCombo QLineEdit {
    border: none;
    background: transparent;
    padding: 0;
    font-weight: 600;
    color: #1D4F57;
}
QPushButton {
    background: #FFFFFF;
    border: 1px solid #D6E0E6;
    border-radius: 8px;
    padding: 7px 14px;
    color: #2A3946;
}
QPushButton:hover {
    background: #F5F9FA;
    border-color: #B8C9D2;
}
QPushButton:pressed {
    background: #EAF1F2;
}
QPushButton:disabled {
    background: #F1F4F6;
    border-color: #E1E7EB;
    color: #9EABB6;
}
QPushButton#ghostButton {
    background: #FFFFFF;
    border: 1px solid #D7E1E7;
    border-radius: 8px;
    padding: 6px 12px;
    color: #354A5C;
    font-size: 9.1pt;
}
QPushButton#ghostButton:hover {
    background: #F3F8F8;
    border-color: #B8CBD3;
    color: #184A52;
}
QPushButton#ghostButton:disabled {
    color: #A2AFBA;
    background: #F5F7F8;
    border-color: #E7EBEE;
}
QPushButton#ghostSmallButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 9px;
    color: #526577;
    font-size: 9pt;
}
QPushButton#ghostSmallButton:hover {
    background: #EDF4F4;
    border-color: #DCE8E8;
    color: #1C5A62;
}
QPushButton#ghostSmallButton:disabled {
    color: #A9B5BF;
}
QPushButton#accentButton {
    background: #1F6F78;
    border: 1px solid #1F6F78;
    border-radius: 8px;
    padding: 7px 15px;
    color: #FFFFFF;
    font-weight: 700;
}
QPushButton#accentButton:hover {
    background: #185E67;
    border-color: #185E67;
}
QPushButton#accentButton:pressed {
    background: #134E56;
}
QPushButton#accentButton:disabled {
    background: #B8CCCF;
    border-color: #B8CCCF;
    color: #F3F7F7;
}
QPushButton#outlineAccentButton {
    background: #F2F9F9;
    border: 1px solid #8CB8BD;
    border-radius: 8px;
    padding: 6px 13px;
    color: #17545C;
    font-weight: 600;
}
QPushButton#outlineAccentButton:hover {
    background: #E2F1F1;
    border-color: #4F969D;
}
QPushButton#outlineAccentButton:disabled {
    color: #98AAB2;
    background: #F5F7F8;
    border-color: #DFE6EA;
}
QPushButton#browseButton {
    background: #F7F9FA;
    border: 1px solid #D8E2E8;
    border-radius: 8px;
    padding: 6px 11px;
    color: #465B6D;
    font-size: 9pt;
}
QPushButton#browseButton:hover {
    background: #EDF5F5;
    border-color: #B2C9CE;
}
QPushButton#browseButton:disabled {
    color: #A5B2BD;
    background: #F1F4F6;
}

/* --------------------------------------------------------------- 顶部来源栏 */
QFrame#sourceBar {
    background: #FFFFFF;
    border: 1px solid #DFE7EB;
    border-radius: 14px;
}
QLabel#sourceBarTitle {
    font-size: 10.4pt;
    font-weight: 700;
    color: #1C2C38;
}
QLabel#sourceBarHint {
    color: #7D8C9A;
    font-size: 8.5pt;
}
QLabel#rulesHint {
    color: #536E79;
    background: #F1F6F6;
    border: 1px solid #E2ECEC;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 8.3pt;
}
QLabel#fieldLabel {
    color: #506273;
    font-size: 8.6pt;
    font-weight: 600;
}
QLabel#versionHint {
    color: #8A98A5;
    font-size: 8.3pt;
}

/* --------------------------------------------------------------- 页签与页面 */
QTabWidget#mainTabs::pane {
    background: #FFFFFF;
    border: 1px solid #DFE7EB;
    border-radius: 16px;
    top: -1px;
}
QTabWidget#mainTabs QTabBar::tab {
    background: transparent;
    color: #657686;
    border: 1px solid transparent;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 9px 20px 8px 20px;
    margin-right: 4px;
    font-size: 9.8pt;
    font-weight: 600;
}
QTabWidget#mainTabs QTabBar::tab:hover {
    color: #1F5F67;
    background: #EAF2F2;
}
QTabWidget#mainTabs QTabBar::tab:selected {
    color: #174F57;
    background: #FFFFFF;
    border: 1px solid #DFE7EB;
    border-bottom: 1px solid #FFFFFF;
    font-weight: 700;
}
QLabel#pageTitle {
    font-size: 13pt;
    font-weight: 700;
    color: #1A2B37;
}
QLabel#pageSubtitle {
    font-size: 8.8pt;
    color: #7B8B99;
}
QLabel#countPill {
    color: #375B67;
    background: #EFF6F6;
    border: 1px solid #DFECEC;
    border-radius: 11px;
    padding: 4px 11px;
    font-size: 8.4pt;
}
QFrame#filterBar {
    background: #F7F9FA;
    border: 1px solid #E6ECEF;
    border-radius: 11px;
}
QLabel#filterHint {
    color: #8D9BA8;
    font-size: 8.2pt;
}
QTableWidget#layerTable, QTableView#modTable, QTreeWidget#logTree, QPlainTextEdit#stackView {
    selection-background-color: #E4F0F0;
    selection-color: #173A42;
}

/* --------------------------------------------------------------- 模组与排序 */
QFrame#tableCard {
    background: #FFFFFF;
    border: 1px solid #E0E8EC;
    border-radius: 12px;
}
QTableView#modTable {
    background: #FFFFFF;
    border: none;
    border-radius: 12px;
    outline: 0;
}
QTableView#modTable::item {
    border: none;
}
QHeaderView {
    background: transparent;
}
QHeaderView::section {
    background: #F7F9FA;
    color: #70808F;
    border: none;
    border-bottom: 1px solid #E7EDF0;
    padding: 0 10px;
    font-size: 8.6pt;
    font-weight: 600;
}
QTableView#modTable QHeaderView::section {
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
}
QTableView#modTable:focus {
    outline: 0;
}
QWidget#emptyPanel, QWidget#tableCard QWidget#emptyPanel {
    background: #FFFFFF;
}
QLabel#emptyScanIcon {
    color: #1F6F78;
    background: #E8F3F2;
    border: 1px solid #CFE5E3;
    border-radius: 33px;
    font-size: 21pt;
    font-weight: 700;
}
QLabel#emptyTitle, QLabel#emptyTitleSmall {
    color: #243844;
    font-size: 13pt;
    font-weight: 700;
}
QLabel#emptySubtitle {
    color: #7E8E9C;
    font-size: 9pt;
    line-height: 1.4;
}
QSplitter::handle {
    background: transparent;
}
QWidget#detailHost {
    background: #FFFFFF;
    border: 1px solid #E0E8EC;
    border-radius: 12px;
}
QScrollArea#detailScroll {
    background: transparent;
    border: none;
    border-radius: 12px;
}
QWidget#detailPanel {
    background: #FFFFFF;
    border-radius: 12px;
}
QLabel#detailEyebrow {
    color: #8B9AA7;
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QLabel#detailTitle {
    color: #1B2D39;
    font-size: 14pt;
    font-weight: 700;
}
QLabel#detailId {
    color: #1F6F78;
    background: #EFF7F7;
    border: 1px solid #DDECEC;
    border-radius: 6px;
    padding: 3px 7px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 9pt;
}
QLabel#detailPill {
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 8.2pt;
    font-weight: 600;
}
QLabel#detailPill[tone="ok"] {
    color: #1C6653;
    background: #E9F5EF;
    border: 1px solid #D3EADD;
}
QLabel#detailPill[tone="error"] {
    color: #A24349;
    background: #FBEFF0;
    border: 1px solid #F1D9DC;
}
QLabel#detailPill[tone="warn"] {
    color: #8A5C16;
    background: #FFF5E3;
    border: 1px solid #F2E2C5;
}
QLabel#detailPill[tone="neutral"] {
    color: #667888;
    background: #F3F6F8;
    border: 1px solid #E4EAEE;
}
QLabel#detailDescription {
    color: #5F7080;
    font-size: 9pt;
    line-height: 1.4;
}
QLabel#detailWarning {
    color: #9C4B4E;
    background: #FCF3F3;
    border: 1px solid #F4DEDF;
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 8.7pt;
}
QFrame#detailDivider {
    color: #E8EDF0;
    background: #E8EDF0;
    border: none;
    max-height: 1px;
}
QLabel#detailSectionTitle {
    color: #334855;
    font-size: 9.3pt;
    font-weight: 700;
}
QLabel#detailSubTitle {
    color: #334855;
    font-size: 9.3pt;
    font-weight: 700;
    padding-top: 5px;
}
QLabel#kvLabel {
    color: #8A98A5;
    font-size: 8pt;
}
QLabel#kvValue {
    color: #2E404E;
    font-size: 9pt;
    line-height: 1.35;
}
QLabel#detailConstraint {
    color: #405563;
    background: #F8FAFB;
    border: 1px solid #E9EEF1;
    border-radius: 7px;
    padding: 6px 8px;
    font-size: 8.7pt;
}
QLabel#detailFootnote {
    color: #8B9AA6;
    font-size: 8.1pt;
    line-height: 1.35;
}
QLabel#detailHintLine {
    color: #617584;
    font-size: 8.9pt;
    line-height: 1.35;
}
QLabel#detailOkLine {
    color: #23685C;
    background: #F0F8F5;
    border: 1px solid #DCEDE5;
    border-radius: 8px;
    padding: 8px 9px;
    font-size: 8.8pt;
}
QLabel#detailIssue {
    color: #4A5C6A;
    font-size: 8.8pt;
    background: #F8FAFB;
    border: 1px solid #E7EDF0;
    border-radius: 6px;
    padding: 6px 8px;
}
QLabel#detailIssue[severity="error"] {
    color: #984148;
    border-color: #F0DBDD;
    background: #FDF6F6;
}
QLabel#detailIssue[severity="warning"] {
    color: #89601F;
    border-color: #F0E3CC;
    background: #FFFBF3;
}
QFrame#miniStat {
    background: #F7F9FA;
    border: 1px solid #E7EDF0;
    border-radius: 8px;
}
QLabel#miniStatValue {
    font-size: 13pt;
    font-weight: 700;
    color: #263C49;
}
QLabel#miniStatValue[tone="error"] { color: #B2494F; }
QLabel#miniStatValue[tone="warn"] { color: #AC7522; }
QLabel#miniStatValue[tone="info"] { color: #347C9B; }
QLabel#miniStatCaption {
    color: #8493A0;
    font-size: 7.8pt;
}
QLabel#overviewDot { font-size: 9pt; }
QLabel#overviewLayerName { color: #425765; font-size: 8.9pt; }
QLabel#overviewLayerCount { color: #7B8C9A; font-size: 8.6pt; }

/* --------------------------------------------------------------- 冲突诊断 */
QScrollArea#conflictScroll {
    background: transparent;
    border: none;
}
QWidget#conflictContainer {
    background: transparent;
}
QFrame#conflictCard {
    background: #FFFFFF;
    border: 1px solid #E4EAEE;
    border-left: 3px solid #9AB0BD;
    border-radius: 10px;
}
QFrame#conflictCard:hover {
    border-color: #C9D7DE;
    border-left-color: #6D95A2;
}
QFrame#conflictCard[severity="error"] { border-left-color: #CC5A60; }
QFrame#conflictCard[severity="warning"] { border-left-color: #D79A3E; }
QFrame#conflictCard[severity="info"] { border-left-color: #5598B5; }
QFrame#conflictCard[ignored="true"] {
    background: #F8FAFB;
    border-left-color: #B4C0CA;
}
QLabel#severityBadge {
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 8pt;
    font-weight: 700;
}
QLabel#severityBadge[severity="error"] {
    color: #A23E44;
    background: #FBE9EA;
}
QLabel#severityBadge[severity="warning"] {
    color: #8E5A12;
    background: #FFF0D7;
}
QLabel#severityBadge[severity="info"] {
    color: #2D6682;
    background: #E6F2F8;
}
QLabel#issueCode {
    color: #8A98A5;
    font-family: "Consolas", monospace;
    font-size: 8pt;
}
QLabel#ignoredBadge {
    color: #7A8996;
    background: #ECF0F3;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
}
QLabel#uncertainBadge {
    color: #8B5305;
    background: #FFF0D2;
    border: 1px solid #F0D7A6;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 600;
}
QLabel#conflictTitle {
    color: #243744;
    font-size: 10.8pt;
    font-weight: 700;
}
QLabel#conflictMessage {
    color: #4F6372;
    font-size: 9.1pt;
    line-height: 1.4;
}
QLabel#conflictMeta {
    color: #728491;
    font-size: 8.4pt;
}
QLabel#conflictDetails {
    color: #5D6F7D;
    background: #F8FAFB;
    border: 1px solid #E9EEF1;
    border-radius: 7px;
    padding: 7px 9px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 8.4pt;
}
QLabel#emptyCheckIcon {
    color: #2C806F;
    background: #E8F4EF;
    border: 1px solid #D1E9DF;
    border-radius: 31px;
    font-size: 21pt;
    font-weight: 700;
}
QLabel#emptyTitle {
    color: #263C48;
    font-size: 12.5pt;
    font-weight: 700;
}

/* --------------------------------------------------------------- 日志诊断 */
QFrame#statCard {
    background: #F7F9FA;
    border: 1px solid #E5ECEF;
    border-radius: 10px;
}
QLabel#statValue {
    color: #263D4A;
    font-size: 15pt;
    font-weight: 700;
}
QLabel#statValue[tone="error"] { color: #B34A51; }
QLabel#statValue[tone="warn"] { color: #AD7624; }
QLabel#statValue[tone="accent"] { color: #1D6C75; }
QLabel#statCaption {
    color: #8494A1;
    font-size: 8pt;
}
QTreeWidget#logTree {
    background: #FFFFFF;
    border: 1px solid #E1E9ED;
    border-radius: 10px;
    outline: 0;
    padding: 2px;
    font-size: 9pt;
}
QTreeWidget#logTree::item {
    height: 34px;
    border-bottom: 1px solid #F0F3F5;
    padding: 0 3px;
}
QTreeWidget#logTree::item:hover {
    background: #F5F9FA;
}
QTreeWidget#logTree::item:selected {
    background: #E4F0F0;
    color: #173E46;
}
QFrame#logDetailPane {
    background: #F8FAFB;
    border: 1px solid #E1E9ED;
    border-radius: 10px;
}
QLabel#logDetailTitle {
    color: #243A47;
    font-size: 11pt;
    font-weight: 700;
}
QLabel#logDetailSource {
    color: #748694;
    font-size: 8.6pt;
}
QPlainTextEdit#stackView {
    background: #15272F;
    color: #DDE9EC;
    border: 1px solid #263E48;
    border-radius: 9px;
    padding: 11px 12px;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 9.4pt;
    selection-background-color: #376E79;
    selection-color: #FFFFFF;
}
QLabel#relatedLabel {
    color: #445D6D;
    background: #EEF5F5;
    border: 1px solid #DDEBEB;
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 8.8pt;
}

/* --------------------------------------------------------------- 导出抽屉 */
QFrame#exportDrawer {
    background: #FFFFFF;
    border-left: 1px solid #D7E1E7;
    border-top: 1px solid #D7E1E7;
    border-top-left-radius: 16px;
}
QLabel#drawerTitle {
    color: #1B2D39;
    font-size: 15pt;
    font-weight: 700;
}
QLabel#drawerEyebrow {
    color: #8494A1;
    font-size: 8pt;
    font-weight: 600;
}
QPushButton#drawerCloseButton {
    background: #F4F7F8;
    border: 1px solid #E2E9ED;
    border-radius: 15px;
    color: #677B8A;
    font-size: 14pt;
    padding: 0;
}
QPushButton#drawerCloseButton:hover {
    background: #E8F0F1;
    color: #24565E;
}
QFrame#exportStatusCard {
    background: #F7F9FA;
    border: 1px solid #E4EBEF;
    border-radius: 10px;
}
QFrame#exportStatusCard[state="ok"] {
    background: #EEF8F3;
    border-color: #D5EBDD;
}
QFrame#exportStatusCard[state="blocked"] {
    background: #FCF1F1;
    border-color: #F1DADC;
}
QLabel#exportStatusDot {
    color: #9AA8B3;
    font-size: 11pt;
}
QLabel#exportStatusDot[state="ok"] { color: #2A8A6B; }
QLabel#exportStatusDot[state="blocked"] { color: #C35359; }
QLabel#exportStatusLabel {
    color: #2D414F;
    font-size: 9.3pt;
    font-weight: 700;
}
QLabel#exportStatusReason {
    color: #647785;
    font-size: 8.2pt;
}
QLabel#drawerSectionTitle {
    color: #354B59;
    font-size: 9.4pt;
    font-weight: 700;
}
QLabel#drawerHint {
    color: #81909D;
    font-size: 8.1pt;
    line-height: 1.35;
}
QPlainTextEdit#configView {
    background: #15272F;
    color: #E3EEF0;
    border: 1px solid #28414B;
    border-radius: 9px;
    padding: 9px 10px;
    font-family: "Consolas", monospace;
    font-size: 9pt;
    selection-background-color: #376E79;
}
QPlainTextEdit#configView[blocked="true"] {
    color: #F0B8B7;
    border-color: #67434A;
    background: #2D2026;
}
QFrame#drawerDivider {
    color: #E7EDF0;
    background: #E7EDF0;
    border: none;
    max-height: 1px;
}
QLabel#savedLabel {
    color: #236652;
    background: #EDF8F2;
    border: 1px solid #D5EBDD;
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 8.3pt;
}
QFrame#safetyNote {
    background: #F7F9FA;
    border: 1px solid #E5ECEF;
    border-radius: 9px;
}
QLabel#safetyTitle {
    color: #415764;
    font-size: 8.7pt;
    font-weight: 700;
}
QLabel#safetyText {
    color: #7A8C99;
    font-size: 8pt;
    line-height: 1.4;
}
QLabel#drawerFooter {
    color: #A0ACB5;
    font-size: 7.8pt;
}

/* --------------------------------------------------------------- 底部状态栏 */
QFrame#statusFooter {
    background: #E8EEF0;
    border-top: 1px solid #D9E3E7;
}
QLabel#statusDot {
    color: #8D9CA8;
    font-size: 10pt;
}
QLabel#statusDot[tone="ok"] { color: #2E8A6E; }
QLabel#statusDot[tone="info"] { color: #2B7D87; }
QLabel#statusDot[tone="busy"] { color: #CE8B2D; }
QLabel#statusDot[tone="error"] { color: #C14F56; }
QLabel#statusLabel {
    color: #4C6170;
    font-size: 8.5pt;
}
QLabel#footerSummary {
    color: #667B8A;
    font-size: 8.4pt;
}
QProgressBar#busyBar {
    background: #D6E1E5;
    border: none;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
    text-align: center;
}
QProgressBar#busyBar::chunk {
    background: #1F6F78;
    border-radius: 3px;
}

/* --------------------------------------------------------------- 滚动条 */
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #C9D5DC;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover { background: #A9BBC6; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #C9D5DC;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::handle:horizontal:hover { background: #A9BBC6; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

/* --------------------------------------------------------------- 规则对话框 */
QDialog#rulesDialog {
    background: #F4F7F8;
}
QLabel#dialogTitle {
    color: #1A2C38;
    font-size: 16pt;
    font-weight: 700;
}
QLabel#dialogSubtitle {
    color: #687D8C;
    font-size: 9pt;
    line-height: 1.4;
}
QFrame#dialogNotice {
    background: #EAF4F3;
    border: 1px solid #D4E8E5;
    border-radius: 10px;
}
QLabel#dialogNoticeText {
    color: #315B62;
    font-size: 8.8pt;
    line-height: 1.45;
}
QLabel#dialogSectionTitle {
    color: #2B414F;
    font-size: 10pt;
    font-weight: 700;
    padding-top: 3px;
}
QLabel#dialogHint {
    color: #81919E;
    font-size: 8.2pt;
}
QTableWidget#layerTable {
    background: #FFFFFF;
    border: 1px solid #DCE6EB;
    border-radius: 10px;
    gridline-color: #EDF1F3;
    outline: 0;
}
QTableWidget#layerTable::item {
    border-bottom: 1px solid #EDF1F3;
    padding: 4px 9px;
    color: #3C5261;
    font-size: 8.5pt;
}
QTabWidget#overrideTabs::pane {
    background: #FFFFFF;
    border: 1px solid #DCE6EB;
    border-radius: 10px;
    top: -1px;
}
QTabWidget#overrideTabs QTabBar::tab {
    background: transparent;
    color: #6F818E;
    border: 1px solid transparent;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 7px 16px;
    margin-right: 3px;
    font-size: 9pt;
    font-weight: 600;
}
QTabWidget#overrideTabs QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1A5961;
    border: 1px solid #DCE6EB;
    border-bottom-color: #FFFFFF;
}
QLabel#dialogTabHint {
    color: #6E8290;
    font-size: 8.4pt;
    line-height: 1.4;
}
QPlainTextEdit#overrideEditor_force_layer,
QPlainTextEdit#overrideEditor_force_after,
QPlainTextEdit#overrideEditor_force_before {
    background: #F9FBFC;
    border: 1px solid #DCE6EB;
    border-radius: 8px;
    padding: 8px;
    color: #29414F;
    selection-background-color: #277681;
}
QLabel#dialogError {
    color: #A74349;
    background: #FCEEEE;
    border: 1px solid #F0D7D9;
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 8.6pt;
}
QLabel#dialogFooterNote {
    color: #8998A4;
    font-size: 8.2pt;
}

/* --------------------------------------------------------------- 导出抽屉新增：单机清单 / Diff */
QScrollArea#exportScroll {
    background: transparent;
    border: none;
}
QWidget#exportScrollContent {
    background: transparent;
}
QComboBox#manifestFormatCombo {
    padding: 5px 22px 5px 9px;
    font-size: 9pt;
}
QPlainTextEdit#manifestView {
    background: #F7FAFB;
    color: #203946;
    border: 1px solid #D8E4E9;
    border-radius: 9px;
    padding: 8px 10px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 9pt;
    selection-background-color: #277681;
    selection-color: #FFFFFF;
}
QPlainTextEdit#manifestView[blocked="true"] {
    color: #995158;
    background: #FDF4F4;
    border-color: #F0D7D9;
}
QLabel#manifestHint {
    color: #81909D;
    font-size: 8.1pt;
}
QLabel#manifestHint[blocked="true"] {
    color: #A34A50;
}
QPushButton#diffButton {
    background: #F3F8FA;
    border: 1px solid #BCD4DD;
    border-radius: 8px;
    padding: 7px 12px;
    color: #1E5562;
    font-size: 9.1pt;
    font-weight: 600;
}
QPushButton#diffButton:hover {
    background: #E5F2F5;
    border-color: #7EAFBD;
}
QPushButton#diffButton:disabled {
    background: #F5F7F8;
    border-color: #E1E8EC;
    color: #9CAAB5;
}
QPushButton#defaultBackupButton {
    background: #FFFFFF;
    border: 1px solid #9FC6D0;
    border-radius: 8px;
    padding: 7px 12px;
    color: #1E5562;
    font-size: 9.1pt;
    font-weight: 600;
}
QPushButton#defaultBackupButton:hover {
    background: #EBF5F7;
    border-color: #6FA5B4;
}
QPushButton#defaultBackupButton:disabled {
    background: #F5F7F8;
    border-color: #E1E8EC;
    color: #9CAAB5;
}

QDialog#diffDialog {
    background: #F4F7F8;
}
QFrame#diffStatusCard {
    background: #F1F7F9;
    border: 1px solid #DCE9ED;
    border-radius: 11px;
}
QFrame#diffStatusCard[state="ok"] {
    background: #EEF8F3;
    border-color: #D4EBDD;
}
QFrame#diffStatusCard[state="changed"] {
    background: #FFF8EA;
    border-color: #F0E0BE;
}
QLabel#diffStatusDot {
    border-radius: 17px;
    font-size: 14pt;
    font-weight: 700;
    color: #2E8068;
    background: #DDF2E7;
}
QLabel#diffStatusDot[state="changed"] {
    color: #96641A;
    background: #FBE9C9;
}
QLabel#diffStatusTitle {
    color: #263D4B;
    font-size: 11pt;
    font-weight: 700;
}
QLabel#diffStatusSummary {
    color: #627787;
    font-size: 8.8pt;
}
QScrollArea#diffScroll {
    background: #FFFFFF;
    border: 1px solid #DCE6EB;
    border-radius: 11px;
}
QWidget#diffScrollContent {
    background: #FFFFFF;
}
QLabel#diffAddedItem {
    color: #1D5F4D;
    background: #EEF8F3;
    border: 1px solid #D6EBDD;
    border-radius: 7px;
    padding: 6px 10px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 9pt;
}
QLabel#diffRemovedItem {
    color: #96454B;
    background: #FCF1F1;
    border: 1px solid #F0D9DB;
    border-radius: 7px;
    padding: 6px 10px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 9pt;
}
QLabel#diffEmptyLine {
    color: #8B9AA6;
    font-size: 8.8pt;
    padding: 3px 2px 5px 2px;
}
QFrame#diffChangeRow {
    background: #F8FAFB;
    border: 1px solid #E1E9ED;
    border-radius: 8px;
}
QLabel#diffChangeId {
    color: #274450;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 9.1pt;
    font-weight: 700;
}
QLabel#diffChangeDetail {
    color: #6D808E;
    font-size: 8.4pt;
}
QLabel#diffNotes {
    color: #7B8D9A;
    background: #F3F7F8;
    border: 1px solid #E2EAEE;
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 8.2pt;
}
"""
