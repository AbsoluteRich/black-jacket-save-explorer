import math
from collections.abc import Callable

import mwcleric as mw
import requests.exceptions
from nicegui import ui
from nicegui.elements.dialog import Dialog
from nicegui.elements.grid import Grid
from nicegui.elements.label import Label
from nicegui.elements.select import Select

import data
import game
import wiki_images


class CardViewer:
    # Private functions
    def __init__(
        self,
        s: data.Save,
        db: data.Database,
        w: mw.wikigg_client.Site | None,
        lbl_card: Label,
        grd_card: Grid,
    ) -> None:
        self.save = s
        self.db = db

        if w is None:
            self.offline = True
        else:
            self.offline = False
            self.images = wiki_images.ImageFetcher(w)

        self.lbl_card = lbl_card
        self.grd_card = grd_card

    def display_card_selector(self, callback: Callable[[Select, Dialog], None]) -> None:
        with ui.dialog() as dlg_all_cards, ui.card():
            options = {}

            for group, suit_or_set, guid in self.db.iterate_cards():
                value = self.db["cards"][group][suit_or_set][guid]
                options[guid] = game.get_readable_name(group, suit_or_set, value)

            sel_all_cards = ui.select(options, with_input=True)
            ui.button(
                "Save", on_click=lambda s=sel_all_cards, d=dlg_all_cards: callback(s, d)
            )
            ui.button("Cancel", on_click=dlg_all_cards.close)
        dlg_all_cards.open()

    # Button callbacks
    def set_vfx(self, card_index: int) -> None:
        with ui.dialog() as dlg_vfx, ui.card():
            for vfx in self.save["DeckSave"]["GameCardSaves"][card_index]["VfxOptions"]:
                # Save needs to be explicitly called here, because of weird Python magic, bind_value bypasses
                # __setitem__
                ui.checkbox(vfx).bind_value(
                    self.save["DeckSave"]["GameCardSaves"][card_index]["VfxOptions"],
                    vfx,
                ).on_value_change(self.save.save)
            ui.button("Close", on_click=dlg_vfx.close)
        dlg_vfx.open()

    def add_card(self) -> None:
        def close_and_save(s: Select, d: Dialog) -> None:
            if s.value is None:
                return
            self.save.add_card(guid=s.value)
            d.close()
            self.render.refresh()

        self.display_card_selector(close_and_save)

    def duplicate_card(self, card_index: int) -> None:
        self.save.add_card(
            guid=None, card_data=self.save["DeckSave"]["GameCardSaves"][card_index]
        )
        self.render.refresh()

    def modify_card(self, card_index: int) -> None:
        def close_and_save(s: Select, d: Dialog) -> None:
            self.save["DeckSave"]["GameCardSaves"][card_index]["GameCardGuid"] = s.value
            self.save.save()
            d.close()
            self.render.refresh()

        self.display_card_selector(close_and_save)

    def flip_card(self, card_index: int) -> None:
        guid = self.save["DeckSave"]["GameCardSaves"][card_index]["GameCardGuid"]
        res = self.db.find_card(guid)

        # If this actually triggers, something has gone horribly wrong
        if res is None:
            return

        group, suit_or_set, value = res

        change_to = "awakened" if group.casefold() == "blank" else "blank"
        for new_guid, new_value in self.db["cards"][change_to][suit_or_set].items():
            if value == new_value:
                self.save["DeckSave"]["GameCardSaves"][card_index][
                    "GameCardGuid"
                ] = new_guid
                self.save.save()
                self.render.refresh()
                return

    def remove_card(self, card_index: int) -> None:
        del self.save["DeckSave"]["GameCardSaves"][card_index]
        self.save.save()
        self.render.refresh()

    # UI handling
    @ui.refreshable_method
    def render(self) -> None:
        cards = self.save["DeckSave"]["GameCardSaves"]
        self.lbl_card.set_text(f"Cards ({len(cards)})")
        self.grd_card.clear()  # Refreshable method doesn't do this??

        with self.grd_card:
            for card_index in range(len(cards)):
                # Read the save file for the current GUID
                guid = self.save["DeckSave"]["GameCardSaves"][card_index][
                    "GameCardGuid"
                ]
                res = self.db.find_card(guid)

                if res is None:
                    ui.label(f"Unknown GUID: {guid}")
                    continue

                # Process GUID name mapping
                group, suit_or_set, value = res

                if self.offline:
                    img_card = ui.interactive_image(size=(300, 525)).classes(
                        "bg-[#DEBA7C] w-24 grid place-items-center"
                    )
                    with img_card:
                        ui.label(
                            game.get_readable_name(group, suit_or_set, value)
                        ).classes("text-center")
                else:
                    # Get image from the Black Jacket wiki (WARNING: API requests begin here)
                    file_name = game.get_wiki_name(group, suit_or_set, value)
                    success, url = self.images.get_url(file_name)

                    if not success:
                        ui.label(f"Image not found: {file_name}")
                        continue

                    img_card = ui.image(url).classes("w-24").props("fit=contain")

                # Create a new image
                with img_card, ui.context_menu():
                    ui.menu_item(
                        "Duplicate",
                        on_click=lambda c=card_index: self.duplicate_card(c),
                    )

                    ui.menu_item(
                        "Set VFX", on_click=lambda c=card_index: self.set_vfx(c)
                    )

                    if game.can_be_awakened(group, suit_or_set, value):
                        if group.casefold() == "blank":
                            ui.menu_item(
                                "Awaken",
                                on_click=lambda c=card_index: self.flip_card(c),
                            )
                        elif group.casefold() == "awakened":
                            ui.menu_item(
                                "Dampen",
                                on_click=lambda c=card_index: self.flip_card(c),
                            )

                    ui.menu_item(
                        "Replace", on_click=lambda c=card_index: self.modify_card(c)
                    )
                    ui.menu_item(
                        "Remove", on_click=lambda c=card_index: self.remove_card(c)
                    )


@ui.page("/content")
def page() -> None:
    save = data.Save()
    database = data.Database()

    try:
        wiki = mw.wikigg_client.Site("blackjacket.wiki.gg", path="/")
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
        wiki = None
        ui.notify(
            f"A connection to the Black Jacket Wiki could not be established. The program is running in offline mode.",
            type="negative",
        )

    # Initialise all UI elements
    lbl_cards = ui.label("Cards").classes("text-lg font-bold")
    ui.label("Changes will only take effect when you Quit to Menu and Continue. Right click on a card to see options.")

    # Card viewer
    with ui.card().classes("w-full"):
        btn_add = ui.button("Add")
        grd_cards = ui.grid(columns=6)

    # Artefacts
    ui.label("Artefacts").classes("text-lg font-bold")
    with ui.card().classes("w-full"):
        ui.label("Placeholder!")

    # Footer
    with ui.footer().classes("bg-dark"):
        with ui.row().classes("w-full justify-between items-center"):
            # Playtime
            with ui.row().classes("gap-2 no-wrap"):
                # https://stackoverflow.com/a/775075
                m, s = divmod(save["SecondsPlayed"], 60)
                h, m = divmod(m, 60)

                s = math.floor(s)
                m = math.floor(m)
                h = math.floor(h)

                ui.icon("timer")
                ui.label("Playtime: ").classes("font-bold")
                ui.label(f"{h}h {m}m {s}s")

            # Seed - changing it is unlikely to have useful results, so this is read-only
            with ui.row().classes("gap-2 no-wrap"):
                ui.label("Seed: ").classes("font-bold")
                lbl_seed = ui.label()

            # Stash coins
            with ui.row().classes("gap-2 no-wrap"):
                ui.label("Stash Coins: ").classes("font-bold")
                num_stash = (
                    ui.number(min=0, value=0).props("dense dark").classes("w-20")
                )

            # Winner pot coins
            with ui.row().classes("gap-2 no-wrap"):
                ui.label("Winner's Pot Coins: ").classes("font-bold")
                num_pot = ui.number(min=0, value=0).props("dense dark").classes("w-20")

            with ui.row().classes("no-wrap"):
                btn_edit = ui.button("Edit Other Values")

    # Bind functionality to UI
    cv = CardViewer(save, database, wiki, lbl_cards, grd_cards)
    btn_add.on_click(cv.add_card)
    # Todo: This can be implemented with ui.json_editor
    btn_edit.on_click(lambda: ui.notify("This feature is a work in progress!"))
    cv.render()

    lbl_seed.set_text(save["Seed"])

    num_stash.validation = num_pot.validation = {
        "Coins are over the cap. ALL of the excess coins will break if you gain new coins.": lambda x: x
        <= 15
    }

    # WARNING: Abstraction breaking occurs here
    num_stash.bind_value(save, "PlayerCoins")
    num_pot.bind_value(save, "WinnersPotCoins")
