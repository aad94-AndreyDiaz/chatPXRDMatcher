"""
pxrd_gui_export.py
============================================================
ExportMixin: resolves output figure/CSV paths (including the
per-shift filename suffixes used by perturbation runs), and
saves/auto-saves the comparison figure and ranked match-list CSV.
Mixed into PXRDMatcherApp (pxrd_app.py).
============================================================
"""

from __future__ import annotations

import csv
from pathlib import Path

from tkinter import messagebox

from pxrd_pipeline import PipelineResult


class ExportMixin:
    @staticmethod
    def _format_shift_for_filename(shift: float) -> str:
        # Filenames cannot safely use a literal '+' on every filesystem /
        # shell workflow, so convert + and - into p/m.
        value = f"{abs(float(shift)):.6f}".rstrip("0").rstrip(".")

        if not value:
            value = "0"

        if shift > 0:
            return f"p{value}"
        if shift < 0:
            return f"m{value}"
        return "0"

    def _shifted_output_path(
        self,
        base_path: Path,
        result: PipelineResult,
    ) -> Path:
        # With perturbation enabled, every run receives a unique filename.
        # A non-perturbed run retains the original filename for backwards
        # compatibility.
        if not result.cfg.perturbation_enabled:
            return base_path

        shift_tag = self._format_shift_for_filename(
            result.two_theta_shift
        )

        return base_path.with_name(
            f"{base_path.stem}_shift_{shift_tag}{base_path.suffix}"
        )

    def _resolve_output_path(
        self,
        result: PipelineResult,
    ) -> Path:
        text = self.output_fig_var.get().strip()

        if text:
            base = Path(text)
        else:
            exp_path = Path(
                self.exp_path_var.get().strip()
            )
            base = exp_path.with_name(
                exp_path.stem + "_comparison.png"
            )

        return self._shifted_output_path(
            base,
            result,
        )

    def _resolve_matchlist_output_path(
        self,
        result: PipelineResult,
    ) -> Path:
        text = self.output_matchlist_var.get().strip()

        if text:
            base = Path(text)
        else:
            exp_path = Path(
                self.exp_path_var.get().strip()
            )
            base = exp_path.with_name(
                exp_path.stem + "_matches.csv"
            )

        return self._shifted_output_path(
            base,
            result,
        )

    # ---------------- figure saving ----------------

    def _auto_save_figure_for_view(self, view: dict):
        result = view["result"]

        try:
            out_path = self._resolve_output_path(result)
            out_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            view["figure"].savefig(
                out_path,
                dpi=150,
            )

            self._append_log(
                f"Saved shift {result.two_theta_shift:+.6f} "
                f"comparison figure to: {out_path}"
            )

        except Exception as exc:
            self._append_log(
                f"Could not auto-save figure for shift "
                f"{result.two_theta_shift:+.6f}: {exc}"
            )

    def _on_save_figure_for_view(self, view: dict):
        result = view["result"]

        try:
            out_path = self._resolve_output_path(result)
            out_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            view["figure"].savefig(
                out_path,
                dpi=150,
            )

            messagebox.showinfo(
                "Saved",
                f"Figure saved to:\n{out_path}",
            )

        except Exception as exc:
            messagebox.showerror(
                "Save failed",
                f"Could not save figure:\n{exc}",
            )

    # ---------------- match-list export ----------------

    def _write_matchlist_csv(
        self,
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
                    self.exp_path_var.get().strip(),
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
            writer.writerow(
                [
                    "# Perturbation range (deg)",
                    result.cfg.perturbation_range,
                ]
            )
            writer.writerow(
                [
                    "# Perturbation run count",
                    result.cfg.perturbation_count,
                ]
            )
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
            # (both already computed in pxrd_pipeline.run_matching_pipeline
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
            writer.writerow(
                [
                    "# Structures scored (post-exclusion)",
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
                        ]
                    )

    def _auto_save_matchlist_for_view(
        self,
        view: dict,
    ):
        result = view["result"]

        try:
            out_path = self._resolve_matchlist_output_path(
                result
            )

            self._write_matchlist_csv(
                result,
                out_path,
            )

            self._append_log(
                f"Saved shift {result.two_theta_shift:+.6f} "
                f"match list to: {out_path}"
            )

        except Exception as exc:
            self._append_log(
                f"Could not auto-save match list for shift "
                f"{result.two_theta_shift:+.6f}: {exc}"
            )

    def _on_save_matchlist_for_view(
        self,
        view: dict,
    ):
        result = view["result"]

        try:
            out_path = self._resolve_matchlist_output_path(
                result
            )

            self._write_matchlist_csv(
                result,
                out_path,
            )

        except Exception as exc:
            messagebox.showerror(
                "Save failed",
                f"Could not save match list:\n{exc}",
            )
            return

        messagebox.showinfo(
            "Saved",
            f"Match list saved to:\n{out_path}",
        )