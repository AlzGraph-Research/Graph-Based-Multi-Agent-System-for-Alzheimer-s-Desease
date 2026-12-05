"""Constants and paths for the pipeline."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ============================================================ config

def data_dir() -> Path:
    return Path(os.environ.get("ALZGRAPH_DATA_DIR") or "data/cache")


def report_dir() -> Path:
    return Path(os.environ.get("ALZGRAPH_REPORT_DIR") or "reports")


OT_URL = "https://api.platform.opentargets.org/api/v4/graphql"
STRING_API = "https://string-db.org/api/json"
REACTOME_API = "https://reactome.org/ContentService"
KEGG_API = "https://rest.kegg.jp"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SPECIES = 9606                                  # Homo sapiens (NCBI taxon ID)
CALLER = "pathway_discovery_course_project"

EMAIL = os.environ.get("NCBI_EMAIL")
API_KEY = os.environ.get("NCBI_API_KEY")
PUBMED_SLEEP = 0.12 if API_KEY else 0.35

# pengumpulan data
MAX_GENES = 20000            # jumlah maksimum gen Open Targets yang diunduh (cukup besar, jadi semua gen penyakit terambil)
SEED_MIN_SCORE = 0.5         # skor Open Targets minimum agar sebuah gen menjadi seed (titik awal pencarian gen baru)
MIN_SEEDS = 30               # kalau gen yang lolos ambang kurang dari ini, ambil 30 gen teratas sebagai seed
MAX_SEEDS = 300              # batas atas jumlah seed, supaya jaringan STRING tidak terlalu besar
PARTNERS_PER_SEED = 10       # jumlah mitra interaksi STRING yang diambil per seed (sumber gen kandidat baru)
STRING_MIN_SCORE = 700       # skor interaksi STRING minimum, skala 0-1000 (700 = keyakinan tinggi)
REACTOME_WORKERS = 5         # jumlah permintaan Reactome yang berjalan bersamaan
REACTOME_SLEEP = 0.2         # jeda (detik) setelah tiap panggilan Reactome yang berhasil, supaya tidak membebani server

# analisis
NOVEL_BELOW = 0.3            # gen non-seed dengan skor Open Targets di bawah ini disebut kandidat "baru" (gen yang tidak ada di Open Targets dihitung 0)
RESTART = 0.3                # peluang random walk melompat kembali ke seed di tiap langkah (makin besar, hasil makin dekat ke seed)
HIDE_FRAC = 0.2              # porsi seed yang disembunyikan di tiap pengacakan evaluasi (20%)
N_REPEATS = 20               # berapa kali evaluasi diulang dengan pengacakan berbeda
RANDOM_SEED = 42             # angka acak tetap supaya evaluasi bisa diulang dengan hasil sama (tidak ada hubungannya dengan "seed gen")
MIN_PATHWAY_GENES = 3        # pathway dengan gen di jaringan kurang dari ini diabaikan
TOP_GENES = 10               # jumlah gen kandidat yang masuk laporan
TOP_PATHWAYS = 10            # jumlah pathway teratas yang masuk laporan
PAPERS_PER_GENE = 5          # jumlah artikel PubMed yang diambil per gen kandidat
REPORT_LANGUAGE = "English"  # bahasa teks hipotesis di laporan (ganti ke "Indonesian" untuk bahasa Indonesia)

# visualisation
K_SEEDS = 4                  # known genes shown per candidate
MIN_PPI = 0.7                # minimum STRING score for drawn edges
N_PW_DRAWN = 5

# metode untuk meranking GEN (semua dievaluasi di analysis.py)
GENE_METHODS = ["rwr", "rwr_degnorm", "sp", "aa", "degree"]   # 4 metode graf + 1 pembanding (degree)
# metode graf yang boleh dipilih sebagai "terbaik" (degree tidak ikut, karena hanya pembanding)
GRAPH_GENE_METHODS = ["rwr", "rwr_degnorm", "sp", "aa"]

# metode untuk meranking PATHWAY
PATHWAY_METHODS = ["rwr_mass", "rwr_sqrt", "sp_mean", "aa_mean", "enrichment", "size"]  # 4 metode graf + 2 pembanding
# metode graf yang boleh dipilih sebagai "terbaik" (enrichment dan size hanya pembanding)
GRAPH_PATHWAY_METHODS = ["rwr_mass", "rwr_sqrt", "sp_mean", "aa_mean"]
COLORS = {"candidate": "#D85A30", "known": "#1D9E75", "pathway": "#BA7517", "disease": "#534AB7"}
