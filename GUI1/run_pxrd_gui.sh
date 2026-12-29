#!/bin/bash
# ============================================================
# run_pxrd_gui.sh
# ------------------------------------------------------------
# Launches the PXRD Cache Matcher GUI (pxrd_app.py).
#
# Can be run from anywhere, e.g.:
#   bash /project/tyson/aad94/GUI/run_pxrd_gui.sh
# or, after `chmod +x run_pxrd_gui.sh`:
#   /project/tyson/aad94/GUI/run_pxrd_gui.sh
#
# It does NOT depend on your current working directory -- it always
# cd's into the GUI directory itself before doing anything else.
# ============================================================

set -e  # stop immediately if any command below fails

GUI_DIR="/project/tyson/aad94/GUI"

echo "Changing to GUI directory: ${GUI_DIR}"
cd "${GUI_DIR}"

echo "Loading Miniforge3 module..."
module load Miniforge3

echo "Activating conda environment: NewDiffractGPT01"
conda activate NewDiffractGPT01

echo "Launching PXRD Cache Matcher GUI..."
python pxrd_app.py