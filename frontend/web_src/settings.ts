// The settings inventory maps directly onto existing MatchConfig keys.
type FieldDefinition = {
  key: string;
  label: string;
  fileKind?: FileKind;
  note?: string;
  full?: boolean;
};
type FieldGroup = {
  id: string;
  title: string;
  description: string;
  fields: FieldDefinition[];
};
const fieldGroups: FieldGroup[] = [
  {
    id: "reference-data", title: "Reference data",
    description: "Self-contained diffraction and full composition data.",
    fields: [
      {key: "cache_file", label: "PXRD cache (.npz)", fileKind: "cache", full: true},
      {key: "mmap_dir", label: "Memory-mapped cache directory", full: true, note: "Blank uses the directory beside the selected cache."}
    ]
  },
  {
    id: "parallel-processing", title: "Parallel processing",
    description: "Manage the CPU workers and cache extraction.",
    fields: [
      {key: "nproc", label: "CPU worker processes"},
      {key: "ranges_per_process", label: "Ranges per process"},
      {key: "extraction_buffer_size", label: "Extraction buffer (bytes)"},
      {key: "rebuild_mmap_cache", label: "Force rebuild of memory-mapped cache", full: true}
    ]
  },
  {
    id: "instrument-matching", title: "Instrument geometry & matching",
    description: "Control diffraction geometry and scoring parameters.",
    fields: [
      {key: "wavelength", label: "Wavelength (Å)"},
      {key: "two_theta_tolerance", label: "2θ tolerance (degrees)"},
      {key: "subclass_count", label: "Subclass strata"},
      {key: "top_n", label: "Top matches"},
      {key: "intensity_match_threshold", label: "Intensity threshold"},
      {key: "intensity_quality_near", label: "Intensity quality (near)"},
      {key: "intensity_quality_floor", label: "Intensity quality (floor)"},
      {key: "intensity_quality_decay", label: "Intensity quality decay"},
      {key: "missing_peak_penalty", label: "Missing-peak penalty"}
    ]
  },
  {
    id: "subclass-guards", title: "Subclass guards",
    description: "Cap subclass weights and penalize unmatched simulated peaks. The intensity cutoff lowers to the weakest observed peak.",
    fields: [
      {key: "subclass_max_share", label: "Maximum subclass share"},
      {key: "extra_peak_penalty", label: "Unexplained-peak penalty"},
      {key: "extra_peak_min_intensity", label: "Simulated intensity cutoff (ceiling)"},
      {key: "shared_peak_credit", label: "Shared peak credit (0 = unique)"}
    ]
  },
  {
    id: "composition-settings", title: "Composition",
    description: "Filter using embedded formulas; known targets use full formulas, guesses use reduced ratios.",
    fields: [
      {key: "included_elements", label: "Required elements (optional)", full: true, note: "Every listed element must be present."},
      {key: "excluded_elements", label: "Excluded elements", full: true, note: "Any listed element removes a candidate. Separate symbols with spaces or commas."},
      {key: "target_composition_known", label: "Known target composition"},
      {key: "target_composition", label: "Target formula"},
      {key: "compositional_guess_enabled", label: "Enable compositional guess"},
      {key: "compositional_guess_composition", label: "Guess formula"}
    ]
  },
  {
    id: "perturbation", title: "Perturbation",
    description: "Apply one signed 2θ shift or compare a symmetric range of shifts.",
    fields: [
      {key: "perturbation_enabled", label: "Enable perturbation experiments", full: true},
      {key: "perturbation_mode", label: "Shift mode", full: true},
      {key: "perturbation_range", label: "Maximum 2θ shift (± degrees)"},
      {key: "perturbation_count", label: "Number of runs"},
      {key: "perturbation_shift", label: "Signed 2θ shift (degrees)", full: true,
        note: "Positive shifts right; negative shifts left. Exactly one run."}
    ]
  },
  {
    id: "output-paths", title: "Output paths",
    description: "Set the destinations for graphical and CSV reports.",
    fields: [
      {key: "output_figure", label: "Output PNG", full: true, note: "Blank saves the figure alongside the experiment."},
      {key: "output_matchlist", label: "Output CSV", full: true, note: "Blank saves the match list alongside the experiment."}
    ]
  }
];
const integerFields = new Set(["nproc", "ranges_per_process", "extraction_buffer_size", "subclass_count", "top_n", "perturbation_count"]);
