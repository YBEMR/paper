# Source from the experiment directory. Keep staging and experimental output separate.
: "${X1_LIBS:?Set X1_LIBS to the absolute path of the four installed packages}"
export X1_LIBS="$(realpath "$X1_LIBS")"
export PAIR="$(realpath "${PAIR:-../x1_ch3_bridge_vs_exact_20261225}")"
export BRIDGE="$(realpath "${BRIDGE:-../x1_ch3_boundary_20261225}")"
export FRONT="$(realpath "${FRONT:-../x1_ch3_front_reserve_20261225}")"
export OLD="$(realpath "${OLD:-../x1_ch3_mechanism_heat_20261225}")"
export FRESH50="$(realpath "${FRESH50:-../x1_ch3_fresh50_20261225}")"
export REG_ROOT="$(realpath "${REG_ROOT:-../..}")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
