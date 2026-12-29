"""
pxrd_frontend/services/export.py
============================================================
ExportMixin: resolves output figure/CSV paths (including the
per-shift filename suffixes used by perturbation runs), and
saves/auto-saves the comparison figure and ranked match-list CSV.
Mixed into PXRDMatcherApp (pxrd_frontend/app/window.py).
============================================================
"""

from __future__ import annotations

from pathlib import Path

from tkinter import messagebox

from pxrd_backend.matching.pipeline import PipelineResult
from pxrd_backend.config.paths import resolve_project_path
from pxrd_backend.reporting.matchlist import write_matchlist_csv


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
            base = resolve_project_path(text)
        else:
            exp_path = result.experimental_file or resolve_project_path(self.exp_path_var.get().strip())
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
            base = resolve_project_path(text)
        else:
            exp_path = result.experimental_file or resolve_project_path(self.exp_path_var.get().strip())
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

    def _write_matchlist_csv(self, result: PipelineResult, out_path: Path) -> None:
        experimental_file = result.experimental_file or resolve_project_path(self.exp_path_var.get().strip())
        write_matchlist_csv(experimental_file, result, out_path)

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
