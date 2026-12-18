# html_to_markdown_converter

A tool that converts websites (*.html-files) to Markdown (*.md-files).
## Project structure
```text
├──dockerfile
├──setup.py
├──README.md
├──html_to_md_converter/
|  ├──__init__.py
|  ├──beatiful.py
|  ├──base.py
|  ├──base.html
|  └──html_to_md_converter.py
├──LICENSE
├──requirements.txt
└──pyvenv.cfg
```
## Setup 
> GO to project folder
```bash
cd /html_to_md_converter
```

> Install required package
1. dockerfile
```bash
docker build -t htmlconverter:01 .
docker run htmlconverter:01
```
2. directly through 
```bash
pip install -r requirements.py
```

## Usage

>1. You can convert a single html-file by
```python
from html_to_md_converter import HtmlToMdConverter
converter = HtmlToMdConverter()
converter.convert_file('file_name', 'export_folder')
```

>2. you can convert all html files in a folder
```python
from html_to_md_converter import HtmlToMdConverter
converter = HtmlToMdConverter()
converter.convert_all_files_in_folder('folder_name', 'export_folder')
```

>3. you can convert all html files in a nested directory
```python
from html_to_md_converter import HtmlToMdConverter
converter = HtmlToMdConverter()
converter.convert_all_files_in_directory_tree('nested_directory', 'export_folder')
```

#### or 
```bash
python3 HtmlToMdConverter/base.py
```