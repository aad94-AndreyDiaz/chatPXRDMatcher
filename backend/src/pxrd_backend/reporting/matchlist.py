"""Write ranked PXRD match reports without importing a GUI."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import TYPE_CHECKING

from pxrd_backend.chemistry.elements import format_excluded_elements, parse_excluded_elements

if TYPE_CHECKING:
    from pxrd_backend.matching.pipeline import PipelineResult


def write_matchlist_csv(
    experimental_file: Path,
    result: PipelineResult,
    out_path: Path,
) -> None:
    out_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with open(
        out_path,
        "w",
        newline="",
        encoding="utf-8",
    ) as f:
        writer = csv.writer(f)

        writer.writerow(
            [
                "# Experimental file",
                str(experimental_file),
            ]
        )
        writer.writerow(
            [
                "# 2theta perturbation shift (deg)",
                f"{result.two_theta_shift:.6f}",
            ]
        )
        writer.writerow(
            [
                "# Perturbation enabled",
                result.cfg.perturbation_enabled,
            ]
        )
        writer.writerow(["# Perturbation mode", result.cfg.perturbation_mode])
        if result.cfg.perturbation_mode == "single":
            writer.writerow(["# Configured single shift (deg)", result.cfg.perturbation_shift])
            writer.writerow(["# Perturbation run count", 1])
        else:
            writer.writerow(["# Perturbation range (deg)", result.cfg.perturbation_range])
            writer.writerow(["# Perturbation run count",
                             result.cfg.perturbation_count if result.cfg.perturbation_enabled else 1])
        writer.writerow(
            [
                "# Cache file",
                str(result.cfg.cache_file),
            ]
        )
        writer.writerow(
            [
                "# Cached structures searched",
                result.number_of_structures,
            ]
        )
        # NEW: these two rows record what the element-exclusion
        # filter actually did for THIS run. Previously
        # result.excluded_elements and result.number_of_structures_scored
        # (both already computed in pxrd_backend.matching.pipeline.run_matching_pipeline
        # and attached to PipelineResult) were only ever written to the
        # Log tab, so a saved CSV gave no way to tell, after the fact,
        # which excluded-elements list produced its matches.
        writer.writerow(
            [
                "# Excluded elements",
                ", ".join(result.excluded_elements)
                if result.excluded_elements
                else "(none)",
            ]
        )
        required = format_excluded_elements(parse_excluded_elements(result.cfg.included_elements))
        writer.writerow(["# Required elements", required or "(none)"])
        writer.writerow(
            [
                "# Structures scored (post-filter)" if required else "# Structures scored (post-exclusion)",
                result.number_of_structures_scored,
            ]
        )
        writer.writerow(
            [
                "# Scoring time (s)",
                f"{result.scoring_elapsed:.2f}",
            ]
        )
        writer.writerow(
            [
                "# Total time (s)",
                f"{result.total_elapsed:.2f}",
            ]
        )
        writer.writerow([])

        writer.writerow(
            [
                "rank",
                "structure_id",
                "full_name",
                "score",
                "composition",
                "structure_index",
            ]
        )

        for (
            rank,
            display_id,
            full_name,
            score,
            composition,
            structure_index,
        ) in result.top_rows:
            writer.writerow(
                [
                    rank,
                    display_id,
                    full_name,
                    f"{score:.6f}",
                    composition,
                    structure_index,
                ]
            )

        if result.target_report:
            writer.writerow([])
            writer.writerow(
                ["# Target composition report"]
            )
            writer.writerow(
                [
                    "structure_id",
                    "full_name",
                    "score",
                    "global_rank",
                    "of",
                    "percentile",
                    "structure_index",
                    "composition",
                ]
            )

            for entry in result.target_report:
                writer.writerow(
                    [
                        entry["display_id"],
                        entry["full_name"],
                        f"{entry['score']:.6f}",
                        entry["rank"],
                        entry["of"],
                        f"{entry['percentile']:.4f}",
                        entry["structure_index"],
                        entry["composition"],
                    ]
                )

