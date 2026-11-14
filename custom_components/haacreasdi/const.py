"""Constants for ha-acre-haasdi."""

from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

DOMAIN = "haacreasdi"

# Submit button names (<input name="...">) on the SPC Home (system_summary) page.
MODE_PARTSET_A = "partset_a_area1"
MODE_PARTSET_B = "partset_b_area1"
MODE_FULLSET = "fullset_area1"
MODE_KEYS = (MODE_PARTSET_A, MODE_PARTSET_B, MODE_FULLSET)
UNSET_KEY = "unset_all_areas"

# Fallback labels, used until the real (panel-configured) labels are seen.
DEFAULT_MODE_LABELS = {
    MODE_PARTSET_A: "Partset A",
    MODE_PARTSET_B: "Partset B",
    MODE_FULLSET: "Fullset",
}
ATTRIBUTION = "Data provided by http://jsonplaceholder.typicode.com/"
