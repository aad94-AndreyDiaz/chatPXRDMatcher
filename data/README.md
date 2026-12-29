# Local data

Place (or symlink) the reference files here:

- `smallCukaCache.npz`: simulated reference diffraction cache.
- `cif_composition_list.csv`: structure/composition lookup.

Both can also be selected from anywhere in the application's Settings tab.
The application extracts the memory-mapped cache beside the NPZ by default.
Experimental patterns can live anywhere; outputs default to the selected
experimental file's directory. Do not commit local datasets or outputs.

The app searches this folder before Downloads, regardless of file age.
Reference filenames may be changed in the runtime defaults; use the ▶
button in Settings to locate the selected reference file.
