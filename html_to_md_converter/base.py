# from html_to_md_converter import HtmlToMdConverter
from html_to_md_converter import HtmlToMdConverter
from beatiful import site_request

siteurl = "https://www.google.com/search?q=how%20to%20select%20multiple%20line%20at%20a%20time%20in%20vim"
site_request(siteurl, "base")
converter = HtmlToMdConverter()
#converter.convert_file(r'<file path>/<.html file> eg base.html', r'To export .md file location')
converter.convert_file(r"base.html",r"/home/ved/Downloads/")
