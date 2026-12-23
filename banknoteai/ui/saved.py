"""What the customer keeps: Found (the identified items) and My photos."""

from __future__ import annotations

from kivy.metrics import dp
from kivy.uix.gridlayout import GridLayout

from banknoteai.chatlogic import entry_items, found_tag
from banknoteai.markup import escape, link
from banknoteai.ui.background import run
from banknoteai.ui.page import PagedPage, app, when
from banknoteai.ui.pictures import Picture, open_photo
from banknoteai.ui.widgets import MUTED, Card, Column, IconButton, Text, beside, dialog, numista_button


def item_lines(item: dict, links: list[str]) -> list[str]:
    """What it is, where that is from, and the credits of its pictures and museum records."""
    if item.get("title"):
        lines = [f"[b]{escape(item['title'])}[/b]" + (f", {escape(item['years'])}" if item.get("years") else "")]
        lines += [escape(item["description"])] if item.get("description") else []
    else:
        lines = ["[b]Catalog item[/b]"]
    if item.get("status"):
        lines.append(f"[i]{escape(item['status'])}[/i]")
    if item.get("numista_id"):  # the record opens with its button below the text
        lines.append(f"Source: Numista · {escape(item['numista_id'])}")
    else:
        lines.append("Source: our AI's suggestion, not verified in the catalog")
    return lines + source_lines(item, links)


def source_lines(item: dict, links: list[str]) -> list[str]:
    """Whose pictures these are, and the museum records with their years, material and size."""
    pictures = [sourced(p.get("source_name") or "Wikimedia Commons", p.get("page"), (p.get("author"), p.get("licence")),
                        ", ", links) for p in item.get("pictures") or []]
    records = [sourced(r.get("source") or "Museum", r.get("url"),
                       (r.get("years"), r.get("material"), r.get("dimensions")), "; ", links)
               for r in item.get("open_sources") or []]
    return [f"{name}{'s' if len(sources) > 1 else ''}: " + "; ".join(sources)
            for name, sources in (("Picture", pictures), ("Museum record", records)) if sources]


def sourced(name: str, url: str | None, about: tuple, between: str, links: list[str]) -> str:
    known = between.join(str(part) for part in about if part)
    return link(name, url, links) + (f" ({escape(known)})" if known else "")


class FoundScreen(PagedPage):
    """Found, 20 items a page. An entry (one chat) shows its items on this page; total_items counts all of them."""

    title = "Found"
    key = "entries"

    def fetch(self, page: int) -> dict:
        return app().api.found(page)

    def show(self, entries: list[dict]) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text("The banknotes and coins you identified, with their catalog links.", color=MUTED))
        if not entries:
            self.body.add_widget(Text("Nothing yet. Start a chat to find a banknote or coin."))
        for entry in entries:  # as on My photos: the pictures, what it is, then the chat and Remove buttons
            card = Card(spacing=8)
            items, several = entry.get("items") or [], entry_items(entry) > 1
            for item in items:
                card.add_widget(self.item(entry, item, several=several))
            about = f"{found_tag(entry).capitalize()}  ·  {entry.get('title') or 'Chat'}"
            about += " (chat deleted)" if entry.get("chat_deleted") else ""
            actions = []
            if not entry.get("chat_deleted"):
                actions.append(IconButton("chats", "Chat", lambda e=entry: app().go("chat", chat_id=e["chat_id"])))
            actions.append(IconButton("unfound", "Remove all" if several else "Remove",
                                      lambda e=entry: self.remove(e, None), kind="danger_soft", width=72))
            card.add_widget(beside(Text(about, size=13, color=MUTED), *actions))
            self.body.add_widget(card)
        self.body.add_widget(Text("Names and descriptions here are written by our AI assistant; the catalog entries "
                                  "are on Numista. Removing an item here does not change its chat.", size=13,
                                  color=MUTED))

    def item(self, entry: dict, item: dict, several: bool = False) -> Column:
        box = Column(spacing=6)
        pictures = item.get("pictures") or []
        row = GridLayout(cols=min(len(pictures), 2) or 1, size_hint_y=None, height=dp(150), spacing=dp(6))
        for picture in pictures[:2] or [None]:
            row.add_widget(Picture([picture["image"]] if picture else [], page=(picture or {}).get("page", ""),
                                   height=150))
        box.add_widget(row)
        links: list[str] = []
        text = Text(markup_text="\n".join(item_lines(item, links)), links=links)
        if several:  # each item has its own Remove; the one at the bottom removes them all
            box.add_widget(beside(text, IconButton("unfound", "Remove", lambda: self.remove(entry, item),
                                                   kind="danger_soft")))
        else:
            box.add_widget(text)
        if (numista := numista_button(item.get("url"))) is not None:
            box.add_widget(numista)
        return box

    def remove(self, entry: dict, item: dict | None) -> None:
        several = entry_items(entry) > 1
        if item is not None and not several:
            item = None  # the last item of an entry is the whole entry

        def chosen(_value):
            run(lambda: app().api.remove_from_found(entry["chat_id"], (item or {}).get("numista_id") or "",
                                                     (item or {}).get("item_id") or ""), lambda _r: self.again())
        question = "Remove this item from Found?" if item is not None or not several \
            else f"Remove all {found_tag(entry)} of this chat from Found?"
        dialog(question, "", [("cancel", "Cancel"), ("remove", "Remove")], chosen, danger=("remove",))


class PhotosScreen(PagedPage):
    """My photos, 20 a page, each as its small copy (thumb_url); a tap opens the saved photo full size in the app
    (asked for only then)."""

    title = "My photos"
    key = "photos"

    def fetch(self, page: int) -> dict:
        return app().api.photos(page)

    def show(self, photos: list[dict]) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text("The photos you uploaded for a search while Save my photos was on (Settings). Only "
                                  "you see them. Tap a photo to see it full size. Removing a photo keeps what was "
                                  "read from it in its chat.", color=MUTED))
        if not photos:
            self.body.add_widget(Text("No saved photos."))
        for photo in photos:
            card = Card(spacing=8)
            card.add_widget(Picture([photo.get("thumb_url") or photo["url"]], height=200,  # url: an older server
                                    on_tap=lambda u=photo["url"]: open_photo(u)))
            texts = Column(spacing=2)
            texts.add_widget(Text(photo.get("chat_title") or "Chat", bold=True))
            texts.add_widget(Text(when(photo.get("created_at")), size=13, color=MUTED))
            card.add_widget(beside(texts,
                                   IconButton("chats", "Chat", lambda p=photo: app().go("chat", chat_id=p["chat_id"])),
                                   IconButton("delete", "Remove", lambda p=photo: self.remove(p), kind="danger_soft",
                                              width=72)))
            self.body.add_widget(card)

    def remove(self, photo: dict) -> None:
        dialog("Remove this photo?", "It is deleted for good. Its chat keeps what was read from it.",
               [("cancel", "Cancel"), ("remove", "Remove photo")],
               lambda _v: run(lambda: app().api.remove_photo(photo["id"]), lambda _r: self.again()),
               danger=("remove",))
