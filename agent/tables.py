"""Holds several files for one question, and how they connect."""
import re
from dataclasses import dataclass
from pathlib import Path

from agent.data_file import load_files
from agent.links import advise, describe_link, find_links

MAX_FILES = 5
MAX_REPORTS = 9000  # characters, for the reports of all files together
MAX_EXAMPLES = 2500  # characters, for the example rows of all files together


@dataclass
class Tables:
    files: dict  # the name of each table and its DataFile
    links: list

    @property
    def dfs(self):
        return {name: file.df for name, file in self.files.items()}

    @property
    def notes(self):
        return [f"{name}: {note}" for name, file in self.files.items() for note in file.notes]

    @property
    def currencies(self):
        return set().union(*(file.currencies for file in self.files.values()))

    @property
    def copies(self):
        return {name: file.copy.name for name, file in self.files.items()}

    @property
    def codes(self):
        return {name: file.codes for name, file in self.files.items() if file.codes}

    def reports(self, question=""):
        """Describe every file. What a small file does not need is left for the bigger ones."""
        left, reports = MAX_REPORTS, {}
        by_size = sorted(self.files, key=lambda name: len(self.files[name].short_report()))
        for number, name in enumerate(by_size):
            limit = left // (len(by_size) - number)
            reports[name] = self.files[name].short_report(question, limit)
            left -= len(reports[name])
        return {name: reports[name] for name in self.files}

    def describe_links(self, for_llm=False):
        lines = [
            describe_link(link) + (advise(link) if for_llm else "") for link in self.links
        ]
        linked = {link[side] for link in self.links for side in ("left", "right")}
        alone = [name for name in self.files if name not in linked]
        if lines and alone:
            lines.append(f"Nothing was found that connects {' or '.join(alone)} to another file.")
        return lines


def name_tables(file_names):
    """Return a short, different name for each file, such as order_items for "Order items.csv"."""
    names = []
    for file_name in file_names:
        stem = re.sub(r"\W+", "_", Path(str(file_name)).stem.lower()).strip("_")[:40] or "table"
        name, number = stem, 2
        while name in names:
            name, number = f"{stem}_{number}", number + 1
        names.append(name)
    return names


def load_tables(paths, status=lambda text: None):
    """Load a dict of file names and paths."""
    if len(paths) > MAX_FILES:
        raise ValueError(f"choose up to {MAX_FILES} files at a time.")
    files = dict(zip(name_tables(paths), load_files(list(paths.values()), status)))
    status("Finding how the files connect...")
    return Tables(files, find_links({name: file.df for name, file in files.items()}))
