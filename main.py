from bs4 import BeautifulSoup
import lxml
from pathlib import Path
import zipfile
from tkinter import filedialog
import shutil
import base64


XHTML_NS = "http://w3.org"

TAG_MAP = {
    "p": "p",
    "emphasis": "em",
    "strong": "strong",
    "strikethrough": "del",
    "sub": "sub",
    "sup": "sup",
    "table": "table",
    "tr": "tr",
    "th": "th",
    "td": "td",
}


def parse_fb2(path: Path | str | None = None):
    books_chapters = []  

    if path is None:
        path = Path(filedialog.askopenfilename(filetypes=[("FB2 files", "*.fb2")]))

    if type(path) is str:
        path = Path(path)

    tree = lxml.etree.parse(path)
    root = tree.getroot()
    book_info = {}

    description = root.xpath('//*[local-name()="description"]')

    if description:
        desc_elem = description[0]

        for child in desc_elem:

            for sub_elem in child.iter():
                sub_tag = lxml.etree.QName(sub_elem).localname
                text = (sub_elem.text or "").strip()
                book_info[sub_tag] = text

    print(book_info.get('book-title', 'Unknown Title'))
    print(book_info.get('first-name', ''), book_info.get('last-name', ''))
    print(book_info.get('coverpage', ''))

    main_body = root.xpath('//*[local-name()="body"][not(@name)]')[0]
    sections = main_body.xpath('./*[local-name()="section"]')

    if not Path("temp").exists():
        Path("temp").mkdir()

    if not Path("temp/META-INF").exists():
        Path("temp/META-INF").mkdir()

    for idx, sec in enumerate(sections):
        xhtml_str = build_chapter_xhtml(sec)
        books_chapters.append((f"content{idx}.xhtml", xhtml_str))

        xhtml_str = xhtml_str.replace(
            "<?xml version='1.0' encoding='utf-8'?>\n" +
            "<html xmlns=\"http://w3.org\" xmlns:epub=\"http://idpf.org\" xmlns=\"http://w3.org\">", 

            "<!DOCTYPE html PUBLIC \"-//W3C//DTD XHTML 1.1//EN\" \"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd\">\n" +
            "<html xmlns=\"http://www.w3.org/1999/xhtml\" xmlns:xlink=\"http://www.w3.org/1999/xlink\" xmlns:fb=\"http://www.gribuser.ru/xml/fictionbook/2.0\">\n" +
            "<head><meta http-equiv=\"content-type\" content=\"text/xhtml; charset=UTF-8\"></meta></head>\n"
            )

        with open(f"temp/content{idx}.html", "w", encoding="utf-8") as f:
            f.write(xhtml_str)

    get_iamges(root)

    with open(f"temp/content.opf", "w", encoding="utf-8") as f:

        with open("book_template/content.opf", "r", encoding="utf-8") as template_file:
            template_content = template_file.read()
            template_content = template_content.replace(
                "%title%", book_info.get('book-title', 'Unknown Title'))
            template_content = template_content.replace(
                "%autor%", f"{book_info.get('first-name', '')} {book_info.get('last-name', '')}")

            content_items = "\n".join([f'<item id="content{i}" href="content{i}.html" media-type="application/xhtml+xml"/>' for i in range(len(sections))])
            references = "\n".join([f'<itemref idref="content{i}" linear="yes"/>' for i in range(len(sections))])

            cover_filename = get_cover_filename(root)

            if cover_filename is not None and Path(f"temp/images/{cover_filename}").exists():
                img_extension = ('jpeg' if Path(cover_filename).suffix.lstrip(".").lower() 
                                 in ('jpg', 'jpeg', 'jpe', 'j') 
                                 else Path(cover_filename).suffix.lstrip(".").lower())
                
                content_items = f'\n<item id="cover" href="images/{cover_filename}" media-type="image/{img_extension}"/>\n' + content_items
                references = '<itemref idref="cover" linear="no"/>\n' + references
                
            template_content = template_content.replace("%items%", content_items)
            template_content = template_content.replace("%references%", references)

        f.write(template_content)

    with open(f"temp/META-INF/container.xml", "w", encoding="utf-8") as f:

        with open("book_template/META-INF/container.xml", "r", encoding="utf-8") as template_file:
            template_content = template_file.read()

        f.write(template_content)

    create_zip(path.name.replace(".fb2", ""))
    shutil.rmtree(Path('temp'))

def fb2_node_to_xhtml(node, depth=1):
    tag = lxml.etree.QName(node).localname

    if tag in TAG_MAP:
        new_elem = lxml.etree.Element(TAG_MAP[tag])
    elif tag == "section":
        new_elem = lxml.etree.Element("div", **{"class": "section"})
        depth += 1
    elif tag == "title":
        h_level = min(depth, 6)
        new_elem = lxml.etree.Element(f"h{h_level}")
    elif tag == "subtitle":
        new_elem = lxml.etree.Element("h3", **{"class": "subtitle"})
    elif tag == "epigraph":
        new_elem = lxml.etree.Element("div", **{"class": "epigraph"})
    elif tag == "text-author":
        new_elem = lxml.etree.Element("p", **{"class": "text-author"})
    elif tag == "cite":
        new_elem = lxml.etree.Element("blockquote")
    elif tag == "poem":
        new_elem = lxml.etree.Element("div", **{"class": "poem"})
    elif tag == "stanza":
        new_elem = lxml.etree.Element("div", **{"class": "stanza"})
    elif tag == "v":
        new_elem = lxml.etree.Element("p", **{"class": "verse"})
    elif tag == "empty-line":
        return lxml.etree.Element("br")
    elif tag == "image":
        href = node.xpath('@*[local-name()="href"]')
        img_name = href[0].lstrip("#") if href else ""
        return lxml.etree.Element("img", src=f"images/{img_name}", alt="")
    elif tag == "a":
        href = node.xpath('@*[local-name()="href"]')
        link = href[0] if href else "#"

        if link.startswith("#") and node.get("type") == "note":
            link = f"notes.xhtml{link}"

        new_elem = lxml.etree.Element("a", href=link)
    else:
        new_elem = lxml.etree.Element("div")

    new_elem.text = node.text

    for child in node:
        if not isinstance(child.tag, str):
            continue

        converted_child = fb2_node_to_xhtml(child, depth)
        converted_child.tail = child.tail
        new_elem.append(converted_child)

    return new_elem

def build_chapter_xhtml(section_elem):
    
    html = lxml.etree.Element(
        "html",
        xmlns=XHTML_NS,
        nsmap={None: XHTML_NS, "epub": "http://idpf.org"},
    )

    body = lxml.etree.SubElement(html, "body")
    body.append(fb2_node_to_xhtml(section_elem, depth=1))

    return lxml.etree.tostring(
        html,
        pretty_print=True,
        xml_declaration=True,
        encoding="utf-8",
    ).decode("utf-8")

def get_cover_filename(root):
    cover_images = root.xpath('//*[local-name()="title-info"]/*[local-name()="coverpage"]/*[local-name()="image"]')

    if not cover_images:
        return None

    hrefs = cover_images[0].xpath('@*[local-name()="href"]')

    if not hrefs:
        return None

    return hrefs[0].lstrip("#")

def get_iamges(root):
    output_dir = Path("temp/images")
    
    if not Path("temp/images").exists():
        Path("temp/images").mkdir()

    binaries = root.xpath('//*[local-name()="binary"]')

    for binary in binaries:
        filename = binary.get("id")

        if not filename or not binary.text:
            continue

        b64_data = "".join(binary.text.split())

        try:
            image_bytes = base64.b64decode(b64_data)

            filepath = output_dir / filename

            with open(filepath, "wb") as f:
                f.write(image_bytes)

            print(f"Saved: {filepath} ({binary.get('content-type')})")
        except Exception as e:
            print(f"Decode error {filename}: {e}")

def create_zip(book_name):
  folder = Path('temp')

  with zipfile.ZipFile(f"{book_name}.epub", "w", compression=zipfile.ZIP_DEFLATED) as zipf:

    for file in folder.rglob("*"):
      
      if file.is_file():
        zipf.write(file, arcname=file.relative_to(folder))

if __name__ == "__main__":
    parse_fb2()
