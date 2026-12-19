# Changelog

## 1.1.0 — 2026-12-19

- 工作台改为冷银印样纸与墨黑大色块的编辑排版：首屏直接输入、选预设、看结果，桌面分栏，手机以可展开的实时结果条衔接输入与结果，保留原有三类计算、校验、持久化与复制/撤销功能。
- 新增独立「工具介绍」对话框，收拢用途、操作步骤、公式、输入边界、结果解读、局限与提示；支持关闭按钮、遮罩、Esc、键盘焦点约束与移动端独立滚动。
- 重审页面、指南、PWA 元数据与说明书的定位和中文文案；更新手机底部可访问的实时结果条，并将剪贴板摘要尾部署名统一为新定位。
- 更新版本化 Service Worker 缓存、PWA 版本、使用指南与 README 真实桌面/手机单屏截图。

## 1.0.0 — 2026-12-19

- First public release of 印相尺 PrintCalc.
- Three local-only darkroom calculators: enlarging exposure with magnification and aperture compensation, local burn/dodge timing, and a geometric exposure test-strip release timetable.
- Plain-language derivation steps beside each result, result-slip copy, reversible per-mode defaults, inline validation, keyboard-accessible tabs, local persistence, strict CSP, PWA metadata, and a script-free offline guide.
- Verified with Node unit and static-integrity tests, a 244-check Chrome/Playwright regression, and six desktop/mobile screenshots. The browser regression covers interactions, extreme values, clipboard output, persistence, corrupt-storage recovery, Service Worker takeover, and offline use.
