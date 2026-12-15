"""
LucidPie — topic matching for the live tutor's illustrations.

Maps a student's question to a common topic by meaning (keywords / synonyms, whole words, longest phrase
wins), so every phrasing of "how does blood move through the heart?" shares ONE cached generated
illustration. The illustrations themselves are real generated images (sketch_pipeline); nothing here
draws. Lewis-structure topics are answered by the vector lewis diagram, not an image.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

TOPICS: Dict[str, Dict[str, Any]] = {
    "plant_vs_animal_cell": {"title": "Plant vs. animal cell",
                             "keywords": ["plant vs animal cell", "plant vs animal cells", "plant and animal cell", "plant and animal cells",
                                          "plant cell vs animal cell", "animal vs plant cell", "animal and plant cells",
                                          "difference between plant and animal cells", "compare plant and animal cells"]},
    "subduction_volcano": {"title": "Subduction and volcano",
                           "keywords": ["subduction", "subduction zone", "ocean plate", "oceanic plate", "plate boundary volcano",
                                        "convergent boundary", "trench and volcano"]},
    "heart": {"title": "The heart", "keywords": ["heart", "hearts", "cardiac", "atrium", "atria", "ventricle", "ventricles", "aorta", "vena cava", "heartbeat",
                           "heart beat", "blood flow", "blood move", "blood moves", "blood travel", "blood travels", "blood pumped", "pumps blood",
                           "circulatory system", "circulation", "heart valves", "septum"]},
    "volcano": {"title": "Volcano", "keywords": ["volcano", "volcanoes", "volcanic", "magma", "lava", "eruption", "eruptions", "erupt", "erupts", "magma chamber", "crater"]},
    "neuron": {"title": "Neuron", "keywords": ["neuron", "neurons", "nerve cell", "nerve cells", "axon", "axons", "dendrite", "dendrites", "myelin", "action potential",
                            "nerve impulse", "nerve signal", "nerve signals", "soma", "node of ranvier", "neurone"]},
    "plant_cell": {"title": "Plant cell", "keywords": ["plant cell", "plant cells", "cell wall", "chloroplast", "chloroplasts", "central vacuole"],
                   "not_if": []},
    "animal_cell": {"title": "Animal cell", "keywords": ["animal cell", "animal cells", "cell organelles", "organelles", "organelle", "parts of a cell", "parts of the cell",
                                 "cell structure", "mitochondria", "mitochondrion", "golgi", "endoplasmic reticulum", "lysosome", "cell membrane",
                                 "human cell", "eukaryotic cell"],
                    "not_if": []},
    "atom": {"title": "The atom", "keywords": ["atom", "atoms", "atomic structure", "proton", "protons", "neutron", "neutrons", "electron shell", "electron shells",
                          "bohr model", "nucleus of an atom", "subatomic"]},
    "dna": {"title": "DNA", "keywords": ["dna", "double helix", "base pair", "base pairs", "nucleotide", "nucleotides", "base pairing", "genetic code"]},
    "water_cycle": {"title": "The water cycle", "keywords": ["water cycle", "hydrologic cycle", "hydrological cycle", "evaporation", "condensation", "precipitation", "transpiration",
                                 "where does rain come from", "how does rain form", "how rain forms", "rain form"]},
    "solar_system": {"title": "The solar system", "keywords": ["solar system", "planets", "order of the planets", "the planets", "planet order", "asteroid belt", "inner planets",
                                  "outer planets", "gas giants"]},
    "lewis_h2o": {"title": "Lewis structure: H₂O", "keywords": ["lewis h2o", "lewis structure of water", "lewis structure for water", "lewis dot structure of water", "lewis water",
                               "water lewis", "h2o lewis", "lewis structure", "lewis structures", "lewis dot", "electron dot", "dot structure"],
                  "not_if": ["co2", "carbon dioxide", "ch4", "methane", "nh3", "ammonia", "nacl", "o2", "n2", "hcl", "so2", "no2", "c2h", "ccl4", "pcl", "bf3", "sf6", "hcn"]},
    "lewis_co2": {"title": "Lewis structure: CO₂", "keywords": ["lewis co2", "co2 lewis", "lewis structure of co2", "lewis structure of carbon dioxide", "carbon dioxide lewis", "lewis carbon dioxide"]},
    "lewis_ch4": {"title": "Lewis structure: CH₄", "keywords": ["lewis ch4", "ch4 lewis", "lewis structure of ch4", "lewis structure of methane", "methane lewis", "lewis methane"]},
    "lewis_nh3": {"title": "Lewis structure: NH₃", "keywords": ["lewis nh3", "nh3 lewis", "lewis structure of nh3", "lewis structure of ammonia", "ammonia lewis", "lewis ammonia"]},
    "lungs": {"title": "The lungs", "keywords": ["lung", "lungs", "respiratory system", "breathing", "breathe", "we breathe", "alveoli", "alveolus", "bronchi", "bronchus",
                           "bronchioles", "trachea", "windpipe", "diaphragm", "gas exchange"]},
    "mitosis": {"title": "Mitosis", "keywords": ["mitosis", "cell division", "cells divide", "cell divides", "prophase", "metaphase", "anaphase", "telophase", "cytokinesis",
                             "phases of mitosis", "stages of mitosis"],
                "not_if": ["meiosis"]},
    "photosynthesis": {"title": "Photosynthesis", "keywords": ["photosynthesis", "photosynthesize", "photosynthesise", "plants make food", "plants make their food",
                                    "how do plants make", "how plants make", "light reactions", "calvin cycle", "chlorophyll"]},
}


def _norm(text: str) -> str:
    t = (text or "").lower()
    t = t.replace("₂", "2").replace("₃", "3").replace("₄", "4").replace("’", "'")
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


LEWIS_CUE = re.compile(r"\b(lewis|dot structure|dot diagram|electron dot|dot and cross)\b")
LEWIS_MOLS = [("lewis_h2o", r"\b(h2o|water)\b"), ("lewis_co2", r"\b(co2|carbon dioxide)\b"),
              ("lewis_ch4", r"\b(ch4|methane)\b"), ("lewis_nh3", r"\b(nh3|ammonia)\b")]
FORMULA = re.compile(r"\b(?:[A-Z][a-z]?\d*){2,}\b")


def _lewis_topic(raw: str, q: str) -> Optional[str]:
    """Lewis requests: the drawing for the named molecule; a molecule we have not drawn -> None
    (the lewis template builds it); no molecule named -> water, the classic first example."""
    for key, rx in LEWIS_MOLS:
        if re.search(rx, q):
            return key
    if FORMULA.search(raw or "") or re.search(r"\b(nacl|hcl|o2|n2|so2|no2|bf3|ccl4|pcl5|sf6|hcn|c2h\w*|ozone|ethene|ethane)\b", q):
        return None
    return "lewis_h2o"


def match_topic(text: str) -> Optional[str]:
    """Map a question (or a model's subject) to a starter-set drawing by keywords / synonyms.

    Whole-word, case- and punctuation-insensitive; the longest matching phrase wins, so 'plant cell'
    beats 'cell membrane' and 'lewis structure of co2' beats 'lewis structure'. Returns None when
    nothing fits (the lesson then uses a structured diagram template, never a placeholder)."""
    q = _norm(text)
    if LEWIS_CUE.search(q):
        return _lewis_topic(text, q)
    best, score = None, 0
    for key, spec in TOPICS.items():
        if key.startswith("lewis_"):
            continue
        if any(f" {_norm(n).strip()} " in q for n in spec.get("not_if", [])):
            continue
        for kw in spec["keywords"]:
            k = " " + _norm(kw).strip() + " "
            if k in q and len(k) > score:
                best, score = key, len(k)
    return best


