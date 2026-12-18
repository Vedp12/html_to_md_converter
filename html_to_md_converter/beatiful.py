#from enum import KEEP

from bs4 import BeautifulSoup, Comment
import requests

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
}

def site_request(site_url:str,htmlname:str):
    responds = requests.get(site_url,headers=headers)
    if responds.status_code == 200:
        soup = BeautifulSoup(responds.text,"html.parser")
        for tag in soup(["meta","link","script","style","nonscript"]):
            tag. decompose()
        for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
            c.extract()
     
        keep ={"href","src"}
        for t in soup.find_all(True):
            t.attrs = {k:v for k,v in t.attrs.items() if k in keep}
        with open(f"{htmlname}.html","w") as file_write: 
            file_write.write(f"{soup.prettify()}")
