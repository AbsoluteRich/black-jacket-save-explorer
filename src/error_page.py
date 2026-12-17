import dataclasses
import json
from collections.abc import Callable, Coroutine
from pathlib import Path

import tomlkit as toml
import tomlkit.exceptions
from nicegui import app, ui
from nicegui.elements.button import Button
from nicegui.elements.icon import Icon
from nicegui.elements.label import Label
from nicegui.elements.spinner import Spinner
from nicegui.events import ClickEventArguments

import config
import main


@dataclasses.dataclass()
class Container:
    readable_name: str
    path: Path
    html_description: str
    callback: Callable[[str], tuple[bool, str]]
    upload_hint: str


def reload_page(_: ClickEventArguments, btn: Button, spn: Spinner, lbl: Label) -> None:
    btn.set_enabled(False)
    spn.set_visibility(True)
    lbl.set_visibility(True)
    ui.navigate.to(main.page)  # Confusing, eh?


def test_data(path: str, obj: dict, valid_keys: tuple[str, ...]) -> tuple[bool, str]:
    if all(key in obj for key in valid_keys):
        return True, path
    else:
        return False, "Invalid file structure!"


def test_save(path: str) -> tuple[bool, str]:
    try:
        with open(path) as f:
            potential_file = json.load(f)
        return test_data(
            path,
            potential_file,
            ("DeckSave", "WinnersPotCoins", "PlayerCoins", "Seed"),
        )
    except json.JSONDecodeError:
        return False, "Not a JSON file!"


def test_database(path: str) -> tuple[bool, str]:
    try:
        with open(path) as f:
            potential_file = toml.load(f)
        return test_data(path, potential_file, ("cards", "artefacts"))
    except toml.exceptions.ParseError:
        return False, "Not a TOML file!"


async def handle_test(
    args: ClickEventArguments,
    path: Coroutine[None, None, tuple[str, ...] | None],
    callback: Callable[[str], tuple[bool, str]],
    ico: Icon,
    lbl: Label,
) -> None:
    # Some stuff to appease type checkers
    p = await path
    btn: Button = args.sender  # type: ignore[bad-assignment]

    if p is None:
        # This code path should never get hit
        return

    # We ensure only one file can be uploaded, so indexing this is safe
    res, message_or_path = callback(p[0])
    ico.classes.clear()
    lbl.classes.clear()

    if res:
        # The reload button isn't disabled, because if you click it before this function is ready you'll just get booted
        # back to this page
        ico.set_name("check").classes("text-positive").set_visibility(True)
        lbl.set_text("Valid.").classes("text-positive").set_visibility(True)
        btn.set_enabled(False)

        # Really gross code
        match callback.__name__:
            case "test_save":
                config.game_save = Path(message_or_path)
            case "test_database":
                config.database_file = Path(message_or_path)
            case _:
                raise RuntimeError(f"Invalid callback of {callback.__name__}")
    else:
        ico.set_name("error").classes("text-negative").set_visibility(True)
        lbl.set_text(message_or_path).classes("text-negative").set_visibility(True)


@ui.page("/error")
def page() -> None:
    containers = [
        Container(
            "game save",
            config.game_save,
            "Save file not found. PLACEHOLDER INSTRUCTIONS",
            # If you've installed the game with Xbox Game Pass, you may need to find your files in a different location
            # - use these steps.
            # <ul class='list-decimal list-inside'>
            #   <li>Step 1: Press Windows + R</li>
            #   <li>Step 2: ???</li>
            #   <li>Step 3: Profit</li>
            # </ul>
            test_save,
            "Black Jacket saves (*.json)",
        ),
        Container(
            "database",
            config.database_file,
            "Database file not found. Get the latest version from <a "
            "href='https://github.com/AbsoluteRich/black-jacket-save-explorer/blob/main/src/database.toml' "
            "target='_blank' class='text-blue-500 hover:underline'>the GitHub repo</a>.",
            test_database,
            "Save Explorer data files (*.toml)",
        ),
    ]

    ui.label(
        "One or more files needed for the program to run could not be found. Please locate them manually."
    )

    with ui.grid(columns=2).classes("size-full"):
        for container in containers:
            with ui.card().classes("w-full") as card:
                if container.path.exists():
                    card.classes("justify-center items-center")
                    ui.icon("done", size="500%", color="positive")
                    ui.label(f"No action needed for {container.readable_name}.")
                else:
                    # NiceGUI can't embed links in text...
                    # Turning off sanitisation, because otherwise the target param will get stripped
                    ui.html(container.html_description, sanitize=False)

                    btn_find = ui.button("Find File")

                    with ui.row().classes("text-xl"):
                        ico_status = ui.icon("search").set_visibility(False)
                        lbl_status = ui.label().set_visibility(False)

                    # THE ATROCITIESSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSS
                    btn_find.on_click(
                        lambda a, uh=container.upload_hint, cb=container.callback, ic=ico_status, lb=lbl_status: handle_test(
                            a,
                            app.native.main_window.create_file_dialog(file_types=(uh,)),
                            cb,
                            ic,
                            lb,
                        )
                    )

    with ui.row().classes("gap-2 align-middle"):
        btn_loader = ui.button("Reload")
        spn_loader = ui.spinner().set_visibility(False)
        lbl_loader = ui.label("Reloading...").set_visibility(False)
        btn_loader.on_click(
            lambda _: reload_page(_, btn_loader, spn_loader, lbl_loader)
        )
