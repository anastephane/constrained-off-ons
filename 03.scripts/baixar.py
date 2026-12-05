"""Etapa 1: extração em massa a partir do catálogo CKAN do ONS.

Exemplos:
    python 03.scripts/baixar.py                          # eólica + solar, série completa
    python 03.scripts/baixar.py --fontes solar --inicio 2025-01
    python 03.scripts/baixar.py --listar                 # só mostra o catálogo
    python 03.scripts/baixar.py --forcar                 # baixa tudo de novo
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

from coff import ckan, config, ingest  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fontes", nargs="+", default=["eolica", "solar"], choices=list(config.DATASETS))
    ap.add_argument("--inicio", help="YYYY-MM")
    ap.add_argument("--fim", help="YYYY-MM")
    ap.add_argument("--formato", default="PARQUET", choices=["PARQUET", "CSV"])
    ap.add_argument("--forcar", action="store_true", help="ignora o manifesto e baixa tudo")
    ap.add_argument("--listar", action="store_true", help="só lista os arquivos do catálogo")
    args = ap.parse_args()

    for fonte in args.fontes:
        rec = ckan.recursos(config.DATASETS[fonte]["ckan_id"], args.formato)
        if not rec:
            print(f"{fonte}: nenhum arquivo {args.formato} no catálogo")
            continue
        print(f"{fonte}: {len(rec)} arquivos {args.formato} no catálogo ({rec[0]['mes']} a {rec[-1]['mes']})")
        if args.listar:
            for r in rec:
                print(f"  {r['mes']}  modificado={r['modificado']}  {r['url']}")
            continue
        arqs = ingest.baixar(fonte, args.inicio, args.fim, args.formato, args.forcar)
        print(f"{fonte}: {len(arqs)} arquivos em {config.DATA_RAW / fonte}\n")


if __name__ == "__main__":
    main()
