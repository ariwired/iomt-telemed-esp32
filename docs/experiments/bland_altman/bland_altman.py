"""
Análise de concordância de Bland-Altman entre o protótipo (ESP32 + MAX30102 + DS18B20) e um
equipamento de referência.

Entrada: CSV com uma linha por par de medições simultâneas e as colunas
    sujeito      identificador do participante
    sinal        spo2 | fc | temp
    referencia   valor do equipamento de referência
    dispositivo  valor reportado pelo protótipo
Opcional: momento, observacao.

Para cada sinal calcula viés (dispositivo - referência), desvio padrão das diferenças, limites de
concordância de 95% (viés ± 1,96 DP) com intervalos de confiança (Bland & Altman, 1999), viés
proporcional (regressão da diferença sobre a média), MAE e Arms, e compara com um critério de
aceitação de referência. Gera um gráfico por sinal e um resumo em Markdown.

Quando há mais de um par por sujeito, os pares do mesmo sujeito não são independentes e o cálculo
simples estreita os limites. Nesse caso o script também calcula os limites para medidas repetidas
(Bland & Altman, 2007, valor verdadeiro variando entre as medidas), que somam a variância entre
sujeitos e a variância dentro do sujeito, e usa esses limites no critério de aceitação.

Uso:
    python bland_altman.py --csv coleta.csv --saida resultados/
    python bland_altman.py --csv dados_calibracao_ds18b20.csv --offset-loo --saida resultados_ds18b20/

--offset-loo trata a coluna "dispositivo" como leitura BRUTA e aplica a cada ponto um offset
calculado sem ele (leave-one-out). Serve para estimar o erro da calibração por offset fixo fora
dos pontos usados para calculá-la.
"""

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# Critérios de referência (podem ser trocados por --criterio sinal=valor):
#   spo2: Arms <= 4 pontos percentuais (ISO 80601-2-61, oxímetros de pulso, faixa 70-100%).
#   fc:   todas as diferenças dentro de ±max(5 bpm, 10%) (ANSI/AAMI EC13, monitores de FC).
#   temp: limites de concordância dentro de ±0,3 °C (precisão de laboratório da ISO 80601-2-56).
CRITERIOS = {"spo2": 4.0, "fc": 5.0, "temp": 0.3}
UNIDADES = {"spo2": "%", "fc": "bpm", "temp": "°C"}
NOMES = {"spo2": "SpO2", "fc": "Frequência cardíaca", "temp": "Temperatura"}


def carregar(caminho: str) -> pd.DataFrame:
    df = pd.read_csv(caminho)
    faltando = {"sujeito", "sinal", "referencia", "dispositivo"} - set(df.columns)
    if faltando:
        raise ValueError(f"Coluna(s) obrigatória(s) faltando: {sorted(faltando)}")
    df["sinal"] = df["sinal"].str.strip().str.lower()
    desconhecidos = set(df["sinal"]) - set(UNIDADES)
    if desconhecidos:
        raise ValueError(f"Sinal desconhecido: {sorted(desconhecidos)} (use spo2, fc ou temp)")
    return df.dropna(subset=["referencia", "dispositivo"]).reset_index(drop=True)


def aplicar_offset_loo(df: pd.DataFrame) -> pd.DataFrame:
    """Calibra cada ponto com o offset médio dos outros pontos do mesmo sinal."""
    df = df.copy()
    for sinal, grupo in df.groupby("sinal"):
        if len(grupo) < 3:
            raise ValueError(f"--offset-loo precisa de pelo menos 3 pares de {sinal}")
        offsets = grupo["referencia"] - grupo["dispositivo"]
        offset_loo = (offsets.sum() - offsets) / (len(offsets) - 1)
        df.loc[grupo.index, "dispositivo"] = grupo["dispositivo"] + offset_loo
        print(f"[{sinal}] offset médio (todos os pontos) = {offsets.mean():.3f}")
    return df


def dp_medidas_repetidas(dif: np.ndarray, sujeitos: np.ndarray) -> float:
    """
    DP total das diferenças com medidas repetidas e valor verdadeiro variando (Bland & Altman, 2007):
    ANOVA de um fator das diferenças por sujeito, variância entre sujeitos + variância dentro do sujeito.
    """
    grupos = [dif[sujeitos == s] for s in np.unique(sujeitos)]
    n_suj, n_total = len(grupos), len(dif)
    media_geral = dif.mean()
    ms_entre = sum(len(g) * (g.mean() - media_geral) ** 2 for g in grupos) / (n_suj - 1)
    ms_dentro = sum(((g - g.mean()) ** 2).sum() for g in grupos) / (n_total - n_suj)
    divisor = (n_total**2 - sum(len(g) ** 2 for g in grupos)) / ((n_suj - 1) * n_total)
    var_entre = max(0.0, (ms_entre - ms_dentro) / divisor)
    return math.sqrt(var_entre + ms_dentro)


def analisar(ref: np.ndarray, disp: np.ndarray, sinal: str, criterio: float, sujeitos: np.ndarray) -> dict:
    dif = disp - ref
    media = (disp + ref) / 2
    n = len(dif)
    n_sujeitos = len(np.unique(sujeitos))
    vies = dif.mean()
    dp = dif.std(ddof=1)
    t = stats.t.ppf(0.975, n - 1)

    # Erro padrão do viés e dos limites (Bland & Altman, 1999).
    ep_vies = dp / math.sqrt(n)
    ep_limite = math.sqrt(3 * dp**2 / n)
    lim_inf, lim_sup = vies - 1.96 * dp, vies + 1.96 * dp

    repetidas = 2 <= n_sujeitos < n
    if repetidas:
        dp_rep = dp_medidas_repetidas(dif, sujeitos)
        lim_rep = (vies - 1.96 * dp_rep, vies + 1.96 * dp_rep)
    else:
        dp_rep, lim_rep = float("nan"), (float("nan"), float("nan"))
    # Limites usados no critério: os de medidas repetidas quando se aplicam.
    lim_criterio = lim_rep if repetidas else (lim_inf, lim_sup)

    # Viés proporcional: a diferença cresce com a magnitude da medida?
    if np.ptp(media) > 0:
        reg = stats.linregress(media, dif)
        inclinacao, p_inclinacao = reg.slope, reg.pvalue
    else:
        inclinacao, p_inclinacao = float("nan"), float("nan")

    arms = math.sqrt(np.mean(dif**2))
    if sinal == "spo2":
        atende = arms <= criterio
        regra = f"Arms <= {criterio:g}"
    elif sinal == "fc":
        tolerancia = np.maximum(criterio, 0.10 * ref)
        atende = bool(np.all(np.abs(dif) <= tolerancia))
        regra = f"diferença absoluta <= max({criterio:g} bpm, 10%)"
    else:
        atende = lim_criterio[0] >= -criterio and lim_criterio[1] <= criterio
        regra = f"limites dentro de ±{criterio:g}"

    return {
        "sinal": sinal,
        "n_pares": n,
        "n_sujeitos": n_sujeitos,
        "vies": vies,
        "ic95_vies": (vies - t * ep_vies, vies + t * ep_vies),
        "dp": dp,
        "limite_inferior": lim_inf,
        "ic95_limite_inferior": (lim_inf - t * ep_limite, lim_inf + t * ep_limite),
        "limite_superior": lim_sup,
        "ic95_limite_superior": (lim_sup - t * ep_limite, lim_sup + t * ep_limite),
        "medidas_repetidas": repetidas,
        "dp_repetidas": dp_rep,
        "limites_repetidas": lim_rep,
        "mae": np.mean(np.abs(dif)),
        "arms": arms,
        "inclinacao": inclinacao,
        "p_inclinacao": p_inclinacao,
        "faixa_referencia": (ref.min(), ref.max()),
        "regra": regra,
        "atende": atende,
        "media": media,
        "diferenca": dif,
    }


def grafico(r: dict, caminho: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    un = UNIDADES[r["sinal"]]
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    ax.scatter(r["media"], r["diferenca"], s=22, alpha=0.75, color="#2b6cb0")
    ax.axhline(r["vies"], color="#1a202c", lw=1.2, label=f"viés = {r['vies']:+.2f} {un}")
    limites = r["limites_repetidas"] if r["medidas_repetidas"] else (r["limite_inferior"], r["limite_superior"])
    for valor in limites:
        ax.axhline(valor, color="#c53030", lw=1, ls="--")
        ax.annotate(f"{valor:+.2f}", xy=(1, valor), xycoords=("axes fraction", "data"),
                    xytext=(-4, 3), textcoords="offset points", ha="right", fontsize=8, color="#c53030")
    ax.axhline(0, color="#a0aec0", lw=0.8, ls=":")
    ax.set_xlabel(f"Média de protótipo e referência ({un})")
    ax.set_ylabel(f"Protótipo - referência ({un})")
    titulo = f"Bland-Altman: {NOMES[r['sinal']]} ({r['n_pares']} pares, {r['n_sujeitos']} sujeito(s))"
    if r["medidas_repetidas"]:
        titulo += "\nlimites para medidas repetidas"
    ax.set_title(titulo, fontsize=10)
    ax.legend(loc="upper left", fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def resumo_markdown(resultados: list[dict]) -> str:
    def ic(par):
        return f"[{par[0]:+.2f}; {par[1]:+.2f}]"

    linhas = [
        "| Sinal | Pares (sujeitos) | Viés [IC95%] | DP | Limites de concordância 95% | Limites, medidas repetidas | MAE | Arms | Viés proporcional (p) | Critério | Atende |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in resultados:
        un = UNIDADES[r["sinal"]]
        linhas.append(
            f"| {NOMES[r['sinal']]} ({un}) | {r['n_pares']} ({r['n_sujeitos']}) "
            f"| {r['vies']:+.2f} {ic(r['ic95_vies'])} | {r['dp']:.2f} "
            f"| {r['limite_inferior']:+.2f} a {r['limite_superior']:+.2f} "
            + (f"| {r['limites_repetidas'][0]:+.2f} a {r['limites_repetidas'][1]:+.2f} " if r["medidas_repetidas"] else "| não se aplica ")
            +             f"| {r['mae']:.2f} | {r['arms']:.2f} "
            f"| {r['inclinacao']:+.3f} ({r['p_inclinacao']:.2f}) | {r['regra']} "
            f"| {'sim' if r['atende'] else 'não'} |"
        )
    return "\n".join(linhas) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Bland-Altman: protótipo vs. equipamento de referência.")
    parser.add_argument("--csv", required=True, help="CSV com os pares de medições")
    parser.add_argument("--saida", default="resultados", help="Pasta para gráficos e resumo")
    parser.add_argument("--offset-loo", action="store_true",
                        help="Trata 'dispositivo' como leitura bruta e calibra com offset leave-one-out")
    parser.add_argument("--criterio", action="append", default=[], metavar="SINAL=VALOR",
                        help="Troca um critério de aceitação, ex.: --criterio temp=0.5")
    args = parser.parse_args()

    criterios = dict(CRITERIOS)
    for item in args.criterio:
        sinal, valor = item.split("=")
        criterios[sinal.strip()] = float(valor)

    df = carregar(args.csv)
    if args.offset_loo:
        df = aplicar_offset_loo(df)

    saida = Path(args.saida)
    saida.mkdir(parents=True, exist_ok=True)

    resultados = []
    for sinal, grupo in df.groupby("sinal", sort=False):
        if len(grupo) < 3:
            print(f"[{sinal}] só {len(grupo)} par(es); são precisos pelo menos 3. Ignorado.")
            continue
        r = analisar(grupo["referencia"].to_numpy(float), grupo["dispositivo"].to_numpy(float),
                     sinal, criterios[sinal], grupo["sujeito"].astype(str).to_numpy())
        resultados.append(r)
        grafico(r, saida / f"bland_altman_{sinal}.png")
        if r["n_sujeitos"] == 1:
            print(f"[{sinal}] {len(grupo)} pares de um único sujeito: os limites valem para essa pessoa e "
                  "não generalizam. Para o artigo, colete vários sujeitos (ver PROTOCOLO.md).")

    if not resultados:
        raise SystemExit("Nenhum sinal com pares suficientes.")

    tabela = resumo_markdown(resultados)
    (saida / "resumo.md").write_text(tabela, encoding="utf-8")
    print()
    print(tabela)
    print(f"Gráficos e resumo salvos em: {saida}")


if __name__ == "__main__":
    main()
