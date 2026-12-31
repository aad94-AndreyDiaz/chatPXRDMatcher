"""Reference-cache provenance supplied by the research team.

This is the audited inorganic reference-cache snapshot, not a live inventory
of whichever cache a user subsequently selects. Counts refer to cache entries.
Keep the web Sources section and desktop Help view synchronized with this data.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

# Each tag is the prefix observed in the audited CompositionCukaCache.npz.
SOURCES = (
    ("Alex3D", "alexandria", 2_082_485),
    ("AFLOW", "aflow", 1_920_233),
    ("OQMD", "oqmd", 477_332),
    ("COD", "cod", 344_377),
    ("PSSCAN175k", "psscan", 176_694),
    ("MP", "mp", 101_693),
    ("Alex2D", "alexandria", 55_623),
    ("AlexConvHull", "alexandria", 22_439),
    ("MC3D", "mc3d", 20_400),
    ("RRUFF", "rruff", 7_191),
    ("Alex1D", "alexandria", 5_187),
    ("MC2D", "mc2d", 1_944),
)
TOTAL = sum(count for _, _, count in SOURCES)

SHORT_NAMES = {
    "alexandria": "Alexandria", "aflow": "AFLOW", "oqmd": "OQMD", "cod": "COD",
    "psscan": "PBEsol / SCAN", "mp": "Materials Project", "mc3d": "Materials Cloud 3D",
    "rruff": "RRUFF / AMCSD", "mc2d": "Materials Cloud 2D",
}


# (Authors, title, publication details, DOI). Authors and bibliographic
# metadata are taken from the research team's supplied citation list.
DATABASES = {
    "alexandria": {
        "name": "Alexandria Materials Database",
        "url": "https://alexandria.icams.rub.de/",
        "refs": (
            ("Th. Cavignac, J. Schmidt, P.-P. De Breuck, A. Loew, T. F. T. Cerqueira, H.-C. Wang, A. Bochkarev, Y. Lysogorskiy, A. H. Romero, R. Drautz, S. Botti and M. A. L. Marques",
             "AI-Driven expansion and application of the Alexandria database",
             "Journal of Physics: Materials 9(2), 025014 (2026)", "10.1088/2515-7639/ae6620"),
        ),
    },
    "aflow": {
        "name": "AFLOW",
        "url": "https://aflow.org/",
        "refs": (
            ("S. Divilov, H. Eckert, S. D. Thiel, S. D. Griesemer, R. Friedrich, N. H. Anderson, M. J. Mehl, D. Hicks, M. Esters, N. Hotz, X. Campilongo, A. Calzolari and S. Curtarolo",
             "AFLOW4: Heading Toward Disorder", "High Entropy Alloys & Materials (2025)", "10.1007/s44210-025-00058-2"),
            ("C. Oses, M. Esters, D. Hicks, S. Divilov, H. Eckert, R. Friedrich, M. J. Mehl, A. Smolyanyuk, X. Campilongo, A. van de Walle, J. Schroers, A. G. Kusne, I. Takeuchi, E. Zurek, M. B. Nardelli, M. Fornari, Y. Lederer, O. Levy, C. Toher and S. Curtarolo",
             "aflow++: A C++ framework for autonomous materials design", "Computational Materials Science 217, 111889 (2023)", "10.1016/j.commatsci.2022.111889"),
            ("C. E. Calderon, J. J. Plata, C. Toher, C. Oses, O. Levy, M. Fornari, A. Natan, M. J. Mehl, G. Hart, M. B. Nardelli and S. Curtarolo",
             "The AFLOW standard for high-throughput materials science calculations", "Computational Materials Science 108A, 233–238 (2015)", "10.1016/j.commatsci.2015.07.019"),
        ),
    },
    "oqmd": {
        "name": "Open Quantum Materials Database (OQMD)",
        "url": "https://oqmd.org/",
        "refs": (
            ("J. E. Saal, S. Kirklin, M. Aykol, B. Meredig and C. Wolverton",
             "Materials Design and Discovery with High-Throughput Density Functional Theory: The Open Quantum Materials Database (OQMD)", "JOM 65, 1501–1509 (2013)", "10.1007/s11837-013-0755-4"),
            ("S. Kirklin, J. E. Saal, B. Meredig, A. Thompson, J. W. Doak, M. Aykol, S. Rühl and C. Wolverton",
             "The Open Quantum Materials Database (OQMD): assessing the accuracy of DFT formation energies", "npj Computational Materials 1, 15010 (2015)", "10.1038/npjcompumats.2015.10"),
        ),
    },
    "cod": {
        "name": "Crystallography Open Database (COD)",
        "url": "https://www.crystallography.net/cod/",
        "links": (("Official citation guidance", "https://wiki.crystallography.net/cod/citing/"),),
        "note": "COD data are dedicated to the public domain under CC0 1.0. Acknowledge the original structural-data authors where applicable.",
        "refs": (
            ("S. Gražulis, A. Daškevič, A. Merkys, D. Chateigner, L. Lutterotti, M. Quirós, N. R. Serebryanaya, P. Moeck, R. T. Downs and A. Le Bail",
             "Crystallography Open Database (COD): an open-access collection of crystal structures and platform for world-wide collaboration", "Nucleic Acids Research 40(D1), D420–D427 (2012)", "10.1093/nar/gkr900"),
            ("S. Gražulis, D. Chateigner, R. T. Downs, A. F. T. Yokochi, M. Quirós, L. Lutterotti, E. Manakova, J. Butkus, P. Moeck and A. Le Bail",
             "Crystallography Open Database – an open-access collection of crystal structures", "Journal of Applied Crystallography 42, 726–729 (2009)", "10.1107/S0021889809016690"),
        ),
    },
    "psscan": {
        "name": "PBEsol and SCAN 175k dataset",
        "url": "https://doi.org/10.1038/s41597-022-01177-w",
        "refs": (
            ("J. Schmidt, H.-C. Wang, T. F. T. Cerqueira, S. Botti and M. A. L. Marques",
             "A dataset of 175k stable and metastable materials calculated with the PBEsol and SCAN functionals", "Scientific Data 9, 64 (2022)", "10.1038/s41597-022-01177-w"),
        ),
    },
    "mp": {
        "name": "Materials Project",
        "url": "https://materialsproject.org/",
        "links": (("CC BY 4.0 license", "https://creativecommons.org/licenses/by/4.0/"),),
        "note": "Materials Project structural data are attributed under CC BY 4.0; the original structures have been processed into simulated PXRD reference patterns.",
        "refs": (
            ("M. K. Horton, P. Huck, R. X. Yang, J. M. Munro, S. Dwaraknath, A. M. Ganose, R. S. Kingsbury, M. Wen, J. X. Shen, T. S. Mathis, A. D. Kaplan, K. Berket, J. Riebesell, J. George, A. S. Rosen, E. W. C. Spotte-Smith, M. J. McDermott, O. A. Cohen, A. Dunn, M. C. Kuner, G.-M. Rignanese, G. Petretto, D. Waroquiers, S. M. Griffin, J. B. Neaton, D. C. Chrzan, M. Asta, G. Hautier, S. Cholia, G. Ceder, S. P. Ong, A. Jain and K. A. Persson",
             "Accelerated data-driven materials science with the Materials Project", "Nature Materials (2025)", "10.1038/s41563-025-02272-0"),
            ("A. Jain, S. P. Ong, G. Hautier, W. Chen, W. D. Richards, S. Dacek, S. Cholia, D. Gunter, D. Skinner, G. Ceder and K. A. Persson",
             "Commentary: The Materials Project: A materials genome approach to accelerating materials innovation", "APL Materials (2013)", "10.1063/1.4812323"),
        ),
    },
    "mc3d": {
        "name": "Materials Cloud Three-Dimensional Structure Database (MC3D)",
        "url": "https://mc3d.materialscloud.org/",
        "links": (("Dataset DOI: 10.24435/materialscloud:jn-ac", "https://doi.org/10.24435/materialscloud:jn-ac"),),
        "refs": (
            ("S. P. Huber, M. Minotakis, M. Bercx, T. Reents, K. Eimre, N. Paulish, N. Hörmann, M. Uhrin, N. Marzari and G. Pizzi",
             "MC3D: The Materials Cloud computational database of experimentally known stoichiometric inorganics", "Digital Discovery 5(3), 1114–1131 (2026)", "10.1039/D5DD00415B"),
        ),
    },
    "rruff": {
        "name": "RRUFF Project and AMCSD",
        "url": "https://www.rruff.net/",
        "links": (("RRUFF citation guidance", "https://www.rruff.net/help/faq/"),),
        "note": "Crystallographic data were obtained from the RRUFF Project. The original crystallographic files were converted into POSCAR format and processed to generate simulated powder X-ray diffraction patterns for integration into the chatPXRDMatcher reference database. Cite the original structure publications and external contributors when applicable.",
        "refs": (
            ("B. Lafuente, R. T. Downs, H. Yang and N. Stone",
             "The power of databases: The RRUFF Project", "In T. Armbruster and R. M. Danisi (eds.), Highlights in Mineralogical Crystallography, De Gruyter, pp. 1–30 (2015)", "10.1515/9783110417104-003"),
            ("R. T. Downs and M. Hall-Wallace",
             "The American Mineralogist Crystal Structure Database", "American Mineralogist 88, 247–250 (2003)", ""),
        ),
    },
    "mc2d": {
        "name": "Materials Cloud Two-Dimensional Structure Database (MC2D)",
        "url": "https://mc2d.materialscloud.org/",
        "links": (("Original dataset DOI: 10.24435/materialscloud:az-b2", "https://doi.org/10.24435/materialscloud:az-b2"),
                  ("Expanded dataset DOI: 10.24435/materialscloud:36-nd", "https://doi.org/10.24435/materialscloud:36-nd")),
        "refs": (
            ("N. Mounet, M. Gibertini, P. Schwaller, D. Campi, A. Merkys, A. Marrazzo, T. Sohier, I. E. Castelli, A. Cepellotti, G. Pizzi and N. Marzari",
             "Two-dimensional materials from high-throughput computational exfoliation of experimentally known compounds", "Nature Nanotechnology 13, 246–252 (2018)", "10.1038/s41565-017-0035-5"),
            ("D. Campi, N. Mounet, M. Gibertini, G. Pizzi and N. Marzari",
             "Expansion of the Materials Cloud 2D Database", "ACS Nano 17(12), 11268–11278 (2023)", "10.1021/acsnano.2c11510"),
        ),
    },
}

SNAPSHOT_NOTE = (
    "Counts describe the audited inorganic reference cache, not the entire upstream databases or "
    "whichever cache is currently loaded. Each count is a cache entry; structures may overlap across sources."
)
PROCESSING_NOTE = (
    "Reference crystal structures from the listed sources were processed to generate simulated powder "
    "X-ray diffraction patterns. The original databases and their publications are credited below."
)
FUNDING_NOTE = "Funding information and grant numbers have not yet been supplied."

START = "        <!-- BEGIN GENERATED SOURCE CATALOG -->"
END = "        <!-- END GENERATED SOURCE CATALOG -->"


def external_link(label: str, url: str) -> str:
    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def render_html() -> str:
    """Render static, offline-capable content. No remote requests are made."""
    lines = [START,
        '        <section aria-labelledby="data-sources-title">',
        '          <h3 id="data-sources-title">Data sources · Inorganic compounds</h3>',
        '          <div class="source-summary">',
        f'            <div><span class="source-metric-label">Reference structures</span><strong id="source-total">{TOTAL:,}</strong></div>',
        f'            <div><span class="source-metric-label">Dataset prefixes</span><strong>{len(SOURCES)}</strong></div>',
        f'            <div><span class="source-metric-label">Source groups</span><strong>{len(DATABASES)}</strong></div>',
        '          </div>',
        f'          <p class="source-note">{escape(SNAPSHOT_NOTE)}</p>',
        '          <div class="source-table-wrap">',
        '            <table class="source-table" aria-label="Reference cache structure counts by database prefix">',
        '              <thead><tr><th scope="col">Prefix</th><th scope="col">Source</th><th scope="col">Structures</th><th scope="col">Share of cache</th></tr></thead>',
        '              <tbody>']
    for tag, group, count in SOURCES:
        share = count / TOTAL * 100
        name = DATABASES[group]["name"]
        lines.append(
            f'                <tr><th scope="row"><code>{escape(tag)}</code></th>'
            f'<td><a href="#cite-{group}" aria-label="{escape(name)} bibliography"><span class="source-full-name">{escape(name)}</span><span class="source-short-name">{escape(SHORT_NAMES[group])}</span></a></td>'
            f'<td class="source-count">{count:,}</td><td><div class="source-share">'
            f'<meter min="0" max="{TOTAL}" value="{count}" aria-label="{escape(tag)} share {share:.2f}%"></meter>'
            f'<span>{share:.2f}%</span></div></td></tr>')
    lines.extend([
        '              </tbody>',
        f'              <tfoot><tr><th scope="row" colspan="2">Total</th><td class="source-count">{TOTAL:,}</td><td class="source-total-share">100%</td></tr></tfoot>',
        '            </table>',
        '          </div>',
        '        </section>',
        '        <section aria-labelledby="bibliography-title">',
        '          <h3 id="bibliography-title">Bibliography</h3>',
        '          <p class="source-note">References grouped by source. Select a DOI to open its publication or dataset.</p>',
        '          <div class="source-citations">'])
    for group, db in DATABASES.items():
        tags = [(tag, count) for tag, key, count in SOURCES if key == group]
        summary = " · ".join(tag for tag, _ in tags)
        lines.extend([
            f'            <article class="source-citation-group" id="cite-{group}">',
            '              <div class="source-citation-header">',
            f'                <div><h4>{escape(db["name"])}</h4><p>{escape(summary)} · {sum(count for _, count in tags):,} entries</p></div>',
            f'                {external_link("Source website", db["url"])}',
            '              </div>',
            '              <ul class="source-reference-list">'])
        for authors, title, publication, doi in db["refs"]:
            link = f' {external_link("DOI: " + doi, "https://doi.org/" + doi)}' if doi else ''
            lines.append(
                f'                <li><strong>{escape(title)}</strong><p>{escape(authors)}.</p>'
                f'<p><cite>{escape(publication)}</cite>.{link}</p></li>')
        lines.append('              </ul>')
        if db.get("links"):
            lines.append('              <div class="source-resource-links">' +
                         " · ".join(external_link(label, url) for label, url in db["links"]) + '</div>')
        if db.get("note"):
            lines.append(f'              <p class="source-attribution">{escape(db["note"])}</p>')
        lines.append('            </article>')
    lines.extend([
        '          </div>',
        '        </section>',
        '        <section aria-labelledby="funding-title">',
        '          <h3 id="funding-title">Funding &amp; acknowledgements</h3>',
        f'          <p class="source-note">{escape(PROCESSING_NOTE)}</p>',
        '          <p class="source-note">We acknowledge the researchers, maintainers and contributors of the reference datasets listed above.</p>',
        f'          <p class="source-note">{escape(FUNDING_NOTE)}</p>',
        '        </section>',
        END,
    ])
    return "\n".join(lines)


def update_web_catalog(path: Path) -> None:
    html = path.read_text(encoding="utf-8")
    start = html.index(START)
    end = html.index(END, start) + len(END)
    path.write_text(html[:start] + render_html() + html[end:], encoding="utf-8")


if __name__ == "__main__":
    update_web_catalog(Path(__file__).parent / "web" / "assets" / "index.html")
