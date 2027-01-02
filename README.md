# Paper Cart

**Follow academic journals, save articles, and track what you read.** Paper Cart runs in your browser and stores your library on your computer. You don't need an account.

![Paper Cart showing a list of new journal articles](docs/images/screenshot-papers.png)

<p align="center">
  <a href="#what-it-does">What it does</a> ·
  <a href="#install-on-a-mac">Install</a> ·
  <a href="#using-paper-cart">Use</a> ·
  <a href="#update-paper-cart">Update</a> ·
  <a href="#uninstall">Uninstall</a> ·
  <a href="#where-your-library-lives">Your library</a> ·
  <a href="#for-developers">For developers</a>
</p>

<p align="center">
  <a href="https://ko-fi.com/sunwookwak"><img src="https://storage.ko-fi.com/cdn/kofi2.png?v=3" height="36" alt="Support Paper Cart on Ko-fi"></a>
</p>

## What it does

- **Find new papers.** Follow journals to see recent articles from [Crossref](https://www.crossref.org), or add an individual article by DOI.
- **Organize your reading.** Move articles between lists, star papers you want to revisit, and undo moves.
- **Browse your library.** Search by keyword, group papers by journal, and select several articles to move at once.
- **Copy references.** Copy an APA or Chicago citation, or a batch of DOIs to paste into Zotero.
- **Track your progress.** See which papers you saved, started, and finished each day, along with your reading streaks.
- **Export abstracts.** Download a Markdown file covering recent issues of one or more journals.
- **Customize the view.** Open **Theme** to choose from eight color themes and two fonts, IBM Plex Serif and IBM Plex Sans. Switch between light and dark modes or follow your system settings.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/screenshot-journals.png" alt="Searching for journals and adding them to the cart">
      <p align="center"><sub>Follow journals</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/screenshot-grouped.png" alt="Articles grouped by journal, with some journals folded">
      <p align="center"><sub>Group by journal and fold the ones you've seen</sub></p>
    </td>
  </tr>
  <tr>
    <td valign="top">
      <img src="docs/images/screenshot-insights.png" alt="Reading insights with a daily graph and streaks">
      <p align="center"><sub>Reading insights</sub></p>
    </td>
    <td valign="top">
      <img src="docs/images/screenshot-dark.png" alt="A keyword search of the All list in dark mode, with a status label on each article">
      <p align="center"><sub>Search every list at once, here in dark mode</sub></p>
    </td>
  </tr>
  <tr>
    <td valign="top">
      <img src="docs/images/screenshot-theme.png" alt="Theme menu with light and dark themes">
      <p align="center"><sub>Pick a theme and font</sub></p>
    </td>
    <td valign="top">
      <img src="docs/images/screenshot-settings.png" alt="Settings for the library folder, citation style, and library files">
      <p align="center"><sub>Settings</sub></p>
    </td>
  </tr>
</table>

**Already installed?** Run `paper-cart` in Terminal to open your library. Keep that window open while you read. Click **Quit** in Paper Cart when you're done.

## Install on a Mac

These instructions work on Apple silicon and Intel Macs. For Linux, see [Install with uv](#install-with-uv). Windows isn't supported yet.

### Install Paper Cart

Open Terminal and run `brew --version`. If you don't see a version number, [install Homebrew](https://brew.sh) first.

Run this command to install Paper Cart and its dependencies from the project's [Homebrew tap](https://github.com/sunwookwak-polisci/homebrew-paper-cart).

```bash
brew install sunwookwak-polisci/paper-cart/paper-cart
```

### Start Paper Cart

```bash
paper-cart
```

Paper Cart opens in your browser. If it doesn't, open the address printed in Terminal. The usual address is [http://127.0.0.1:8000](http://127.0.0.1:8000). Paper Cart picks another port if that one is busy.

Keep the Terminal window open. If you close the browser tab, run `paper-cart` again to reopen it.

### Stop Paper Cart

Click **Quit** at the top of the page or press **Control + C** in Terminal. Paper Cart saves changes as you go. Closing the browser tab leaves the app running.

## Using Paper Cart

### Follow your first journals

1. Open **Journals**.
2. Enter a journal name, such as *Nature*, and click **Search**.
3. Select the journals you want and click **Add to cart**. You can repeat the search to add more journals.
4. Click **Subscribe** to follow every journal in the cart.

The first check for each journal looks back 90 days. You can keep using the app while it fetches articles. Open **Papers → New** to see the results.

Paper Cart checks your subscriptions each time it starts. Click **Update** to check again. To stop following a journal, click **Unsubscribe** under **Journals**. Articles already in your library stay there.

### Add a paper by DOI

You can add an older article or one from a journal you don't follow. On any paper list, open **Add a paper by DOI**, paste the DOI or a `doi.org` link, and choose **New**, **To Read**, **In Progress**, or **Done**.

Paper Cart looks up the article in Crossref without subscribing you to the journal. If the article is already in your library, Paper Cart moves it to the list you chose. Click **Show it** to find the article in that list.

### Keep track of what you read

Use the buttons on an article card to change its reading status.

| Status | What it means |
| --- | --- |
| **New** | Newly added or moved back for review |
| **To Read** | Saved for later |
| **In Progress** | Currently reading |
| **Done** | Finished |
| **Dismissed** | Set aside with **Dismiss** |
| **Removed** | In the trash, where you can still restore it |

Click the **star** at the top right of a card to add the article to **Starred**, next to **In Progress**. Click again to unstar it. Stars are independent of reading status, so a paper stays starred as you move it from **To Read** to **Done**.

**All** shows every article outside the trash. **Starred** narrows that list to your picks. Both tabs let you see and change each article's status.

To remove an article, click **Dismiss**, then open **Dismissed** and click the card's trash icon. To restore it, open the trash at the end of the navigation bar and choose a status. A restored article keeps its star.

**Undo** (⌘Z) reverses the last status change. **Redo** (⇧⌘Z) reapplies it. A batch move counts as one step. Paper Cart remembers up to 100 moves while the same library is open.

### Find articles

- **Search.** Enter keywords in the current list, or open **All** to search across statuses. Each word must appear somewhere in the title, authors, abstract, journal name, or DOI.
- **Sort.** Articles appear newest first by default. Choose **Oldest first** to reverse the order. Each list remembers your choice.
- **Group by journal.** Choose **Date** to put the journal with the newest article first, or **Alphabetical** to sort by name. With **Custom**, drag a journal by its handle or use the arrows to move it.
- **Fold journals.** Click a journal name to hide or show its papers. **Fold all** and **Expand all** apply to every group. Paper Cart remembers which journals you folded.
- **Read abstracts.** Click **Abstract** on one card or **Expand abstracts** for the whole list. Click the article title or DOI to open the publisher's page.

### Select articles and copy citations

- **Move several articles.** Check the boxes beside their titles, then choose a status above the list. **Select all shown** selects the current search results and skips folded journals.
- **Copy DOIs.** Select articles and click **Copy DOIs**. Paste the list, one DOI per line, into Zotero's **Add by Identifier**.
- **Copy a citation.** Click **Copy citation** beside an article's DOI. Choose **APA 7th** or **Chicago author-date 17th** under **Settings → Citation style**. Rich-text pastes can preserve italics. Check capitalization and any missing details against the published article.

  <img src="docs/images/screenshot-citation.png" width="680" alt="Two selected articles, with Copy DOIs above the list and Copy citation beside each DOI">

### Reading insights

Open **Insights** to see your reading activity by day. Choose **Sorted** for papers you put in **To Read**, **Started** for **In Progress**, or **Finished** for **Done**.

Each paper counts once per activity, on the first day it reached that status. For example, a new paper you move straight to **Done** counts only as finished. Undoing that move reverses the count.

- **Explore a day.** Hover over a square for the count or click it to see the papers. You can also use the arrow keys and press **Return**.
- **Change the date range.** The graph opens on the last 365 days. Enter a year and click **Show**, or choose **All time**.
- **Check your streak.** A streak counts consecutive days with at least one paper for the selected activity across your library. A streak through yesterday stays current today.
- **Download data.** The CSV links let you save the list of papers, daily totals, or monthly totals.

Dates follow your computer's local calendar. Older libraries may have gaps because earlier versions only recorded the most recent status change.

### Export abstracts

In **Journals**, scroll to **Export abstracts**, select the journals you want, and enter the number of recent issues per journal (1–30). Click **Export abstracts** to download a Markdown file with titles, authors, DOIs, and available abstracts.

The export uses Crossref directly, so it can include older articles and leaves your library unchanged. Articles without abstracts still appear in the file.

For a large export, follow the progress bar or click **Cancel**. You can browse other pages while it runs. Return to **Journals** to get the download.

<img src="docs/images/screenshot-export.png" width="680" alt="Export abstracts with a progress bar and a Cancel button">

## Update Paper Cart

The **Update** button fetches articles. If you installed Paper Cart with Homebrew, the app also checks for new versions at startup. To upgrade, quit Paper Cart and run these commands in Terminal.

```bash
brew update
brew upgrade paper-cart
paper-cart
```

Upgrading preserves your library. If you installed with uv, follow the [uv instructions](#install-with-uv).

## Uninstall

Quit Paper Cart, then run this command in Terminal.

```bash
brew uninstall paper-cart
```

To remove the Homebrew tap as well, run `brew untap sunwookwak-polisci/paper-cart`.

Uninstalling leaves your library in place for a future reinstall. If you also want to delete your data, check the [library folder](#where-your-library-lives) first. It may contain several libraries. Back up anything you want to keep before moving files to the Trash.

## Where your library lives

Open **Settings** to see the **Current folder** and the library file marked **In use**. Terminal also prints both at startup. The default library file is `library.sqlite`.

To open the default folder on a Mac, press **Shift + ⌘ + G** in Finder, paste this path, and press **Return**.

```text
~/Library/Application Support/Paper Cart
```

### Settings

- **Back up your library.** Under **Export**, click **Download** to save a copy of the active SQLite file.
- **Import a library.** Choose a `.sqlite` file, check **Add or replace this library file**, and click **Import**. An import replaces any library with the same name, even the one in use. Enter a new **File name** to keep both copies.
- **Switch libraries.** To open a different library, including one you just added, click **Use** beside its name under **Library files**. **Use** and **Rename** take effect immediately.
- **Change folders.** Enter the full path under **Library folder**, click **Save**, then quit and restart Paper Cart. Your existing files stay in their original folder. Choosing an empty folder starts a new library.

### Optional contact email for Crossref

To use [Crossref's polite access option](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/), save a copy of [`config.example.toml`](config.example.toml) as `config.toml` in your library folder and fill in `contact_email`. Paper Cart includes that address in requests to Crossref. Leave it blank to use public access.

## How Paper Cart finds new articles

Paper Cart sends journal searches, journal identifiers, and DOI lookups to [Crossref](https://api.crossref.org). Searches within your library, reading statuses, and stars stay on your computer.

- For each journal, Paper Cart checks both publication dates and the dates Crossref created its records. An older article can appear under **New** if Crossref added it recently.
- The first check looks back 90 days. Later checks start seven days before the last successful check to help catch late entries.
- Paper Cart stores each DOI once. When it sees the same DOI again, it updates the article details and preserves your reading status and star.
- Coverage depends on the records publishers supply. Editorials and corrections can appear if Crossref lists them as journal articles. Abstracts appear when available.

## For developers

### Install with uv

On Linux or macOS, install [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/) first. This command installs Paper Cart from the repository's default branch, which may include unreleased changes.

```bash
uv tool install git+https://github.com/sunwookwak-polisci/Paper-Cart
paper-cart
```

If your shell can't find `paper-cart`, run `uv tool update-shell` and open a new terminal. To [upgrade the tool](https://docs.astral.sh/uv/concepts/tools/#upgrading-tools), run `uv tool upgrade paper-cart`. Only Homebrew installs show update notices.

On Linux, the default library folder is `~/.local/share/paper-cart`, or `$XDG_DATA_HOME/paper-cart` if `XDG_DATA_HOME` is set.

### Run from a checkout

Paper Cart requires Python 3.11 or later. Quit any running instance before starting the checkout so you open the code and library you intend to test.

```bash
git clone https://github.com/sunwookwak-polisci/Paper-Cart.git
cd Paper-Cart
uv sync
uv run paper-cart --data-dir data
```

This creates a separate library in the checkout's `data/` folder on first use. You can also run `uv run python -m paper_cart --data-dir data`. Add `--no-browser` to start without opening a browser.

Run the test suite with `uv run pytest`.

### Choosing the library folder

Paper Cart uses the first available option in this order.

1. The `--data-dir` command-line argument
2. The `PAPER_CART_DATA` environment variable
3. The folder saved in **Settings**
4. The default folder for your operating system

### Keeping your data out of commits

Git ignores `data/`, `*.sqlite`, and SQLite sidecar files. Keep your local `config.toml` inside `data/` when using the checkout example. A `config.toml` at the repository root is outside that ignore rule. Keep personal journal lists, reading history, and contact details out of commits.

### Releases

See the [Homebrew packaging guide](packaging/homebrew/README.md) for the formula and release steps.

## Credits

Paper Cart was inspired by [Paper Picnic](https://paper-picnic.com/about).

The color themes draw on these palettes.

- [Dracula and Alucard](https://draculatheme.com/spec) (the free, open-source Dracula palette)
- [Tokyo Night](https://github.com/enkia/tokyo-night-vscode-theme)
- [Ayu](https://github.com/ayu-theme/ayu-vim)
- [Solarized](https://ethanschoonover.com/solarized/)

## License

Paper Cart is released under the [MIT License](LICENSE). The bundled IBM Plex Sans, IBM Plex Serif, Source Sans 3, and Source Serif 4 fonts are distributed under the SIL Open Font License. See the [font license files](paper_cart/static/fonts/).
