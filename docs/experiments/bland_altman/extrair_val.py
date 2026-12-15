"""
Extrai as linhas de diagnóstico VAL do log serial do firmware e resume a disponibilidade de cada sinal.

O firmware imprime, a cada publicação (5 s):
    VAL;t_ms;spo2;fc;temp_bruta;temp_calibrada;estavel;correlacao_ppg
com "null" quando o sinal não teve leitura com qualidade.

Uso (capturando o serial durante a coleta):
    pio device monitor -b 115200 | tee coleta_P01.log
    python extrair_val.py coleta_P01.log --saida val_P01.csv
"""

import argparse

import pandas as pd

COLUNAS = ["t_ms", "spo2", "fc", "temp_bruta", "temp_calibrada", "estavel", "correlacao_ppg"]


def extrair(caminho: str) -> pd.DataFrame:
    linhas = []
    with open(caminho, encoding="utf-8", errors="replace") as f:
        for linha in f:
            linha = linha.strip()
            if not linha.startswith("VAL;"):
                continue
            campos = linha.split(";")[1:]
            if len(campos) != len(COLUNAS):
                continue
            linhas.append(campos)
    df = pd.DataFrame(linhas, columns=COLUNAS).replace("null", pd.NA)
    return df.apply(pd.to_numeric, errors="coerce")


def main():
    parser = argparse.ArgumentParser(description="Extrai as linhas VAL do log serial.")
    parser.add_argument("log", help="Arquivo com a saída do monitor serial")
    parser.add_argument("--saida", help="CSV de saída (opcional)")
    args = parser.parse_args()

    df = extrair(args.log)
    if df.empty:
        raise SystemExit("Nenhuma linha VAL encontrada. O firmware gravado é o de src/main.cpp?")

    duracao_s = (df["t_ms"].iloc[-1] - df["t_ms"].iloc[0]) / 1000
    print(f"{len(df)} publicações em {duracao_s:.0f} s")
    for sinal, nome in (("spo2", "SpO2"), ("fc", "FC"), ("temp_calibrada", "Temperatura")):
        disponivel = df[sinal].notna().mean()
        print(f"  {nome:12s} com leitura válida em {disponivel:.0%} das publicações")
    print(f"  Temperatura estabilizada em {df['estavel'].eq(1).mean():.0%} das publicações")

    if args.saida:
        df.to_csv(args.saida, index=False)
        print(f"Salvo em {args.saida}")


if __name__ == "__main__":
    main()
