# invoices_tool

## 使用前须知

本项目没有做安全性加固，请勿将项目在公网上运行，容易造成隐私泄露等危害。

## 运行步骤

1. 安装依赖
```bash
pip install Flask PyMuPDF Pillow pytesseract
```
2. 安装本地OCR程序
Windows: 前往 [Tesseract 官方 GitHub](https://github.com/UB-Mannheim/tesseract/releases/tag/v5.4.0.20240606) 下载 .exe 安装包。
注意在安装时，勾选 Chinese Simplified (简体中文) 语言包。
3. 运行程序
```bash
python .\app.py
```
程序默认会运行在 localhost:5000 上。