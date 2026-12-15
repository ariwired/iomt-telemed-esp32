"""
Avalia se o historico recente do paciente (tendencia) ajuda a PREVER piora, e nao apenas a reconstruir o risco
do instante atual.

Por que outra tarefa: no modelo de producao o rotulo (NEWS2 simplificado) e uma funcao deterministica das mesmas
3 variaveis de entrada do instante atual. Nesse desenho a tendencia nao tem como ajudar, porque o rotulo nao
depende dela. Aqui o rotulo vem do futuro:

    Alerta precoce: para cada janela em que o paciente ainda NAO esta em risco alto (NEWS2 simplificado < 4),
    prever se ele chega a risco alto (>= 4, HIGH ou CRITICAL) em alguma janela das proximas --horizonte-h horas.

Compara, com validacao cruzada agrupada por paciente (subject_id), repetida:
  1. NEWS2 atual: a pontuacao do instante atual usada diretamente como preditor (linha de base, sem treino).
  2. RF instante: Random Forest com spo2, fc e temp do instante atual.
  3. RF instante + tendencia: acrescenta a variacao de cada sinal em relacao a ~1 h antes.

Metricas: AUROC e AUPRC (area sob a curva precisao-recall, mais informativa quando o evento e raro), com
media +/- desvio padrao entre os folds e a diferenca pareada entre os modelos fold a fold.

Uso:
    python avaliar_alerta_precoce.py --dataset dataset_treino.csv
"""

import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve
from sklearn.model_selection import StratifiedGroupKFold

from prepare_data import pontuar_news2

FEATURES_INSTANTE = ["spo2", "fc", "temp"]
FEATURES_TENDENCIA = ["delta_spo2_1h", "delta_fc_1h", "delta_temp_1h", "tem_historico_1h"]
LIMIAR_RISCO_ALTO = 4  # NEWS2 simplificado >= 4 -> HIGH ou CRITICAL


def carregar(caminho: str) -> pd.DataFrame:
    df = pd.read_csv(caminho, parse_dates=["hora"])
    faltando = {"icustay_id", "hora", "spo2", "fc", "temp"} - set(df.columns)
    if faltando:
        raise ValueError(
            f"Coluna(s) faltando: {sorted(faltando)}. Gere o dataset com o prepare_data.py atual, "
            "que inclui o horario de cada janela."
        )
    if "subject_id" not in df.columns:
        df["subject_id"] = df["icustay_id"]
    df = df.sort_values(["icustay_id", "hora"]).reset_index(drop=True)
    df["score"] = [pontuar_news2(s, f, t) for s, f, t in zip(df["spo2"], df["fc"], df["temp"])]
    return df


def adicionar_tendencia(df: pd.DataFrame, lag_min: int = 60, tolerancia_min: int = 30) -> pd.DataFrame:
    """Variacao de cada sinal em relacao a janela mais proxima de ~lag_min minutos antes."""
    alvo = df[["icustay_id", "hora"]].copy()
    alvo["linha"] = np.arange(len(df))
    alvo["hora_ref"] = alvo["hora"] - pd.Timedelta(minutes=lag_min)

    passado = df[["icustay_id", "hora", "spo2", "fc", "temp"]].rename(
        columns={"hora": "hora_ref", "spo2": "spo2_ref", "fc": "fc_ref", "temp": "temp_ref"}
    )
    junto = pd.merge_asof(
        alvo.sort_values("hora_ref"), passado.sort_values("hora_ref"),
        on="hora_ref", by="icustay_id", direction="nearest",
        tolerance=pd.Timedelta(minutes=tolerancia_min),
    ).sort_values("linha")

    df = df.copy()
    tem = junto["spo2_ref"].notna().to_numpy()
    for sinal in ("spo2", "fc", "temp"):
        delta = df[sinal].to_numpy() - junto[f"{sinal}_ref"].to_numpy()
        df[f"delta_{sinal}_1h"] = np.where(tem, delta, 0.0)
    df["tem_historico_1h"] = tem.astype(int)
    return df


def rotular_piora(df: pd.DataFrame, horizonte_h: float) -> pd.DataFrame:
    """Maior pontuacao NEWS2 nas janelas (t, t + horizonte] da mesma internacao."""
    df = df.copy()
    maximo_futuro = np.full(len(df), np.nan)
    horizonte = np.timedelta64(int(horizonte_h * 60), "m")
    for _, grupo in df.groupby("icustay_id", sort=False):
        tempos = grupo["hora"].to_numpy().astype("datetime64[m]")
        scores = grupo["score"].to_numpy()
        inicio = np.searchsorted(tempos, tempos, side="right")
        fim = np.searchsorted(tempos, tempos + horizonte, side="right")
        for posicao, (a, b) in zip(grupo.index, zip(inicio, fim)):
            if b > a:
                maximo_futuro[posicao] = scores[a:b].max()
    df["score_futuro_max"] = maximo_futuro
    return df


def avaliar(df: pd.DataFrame, n_splits: int, n_repeats: int, seed: int):
    y = (df["score_futuro_max"] >= LIMIAR_RISCO_ALTO).astype(int).to_numpy()
    grupos = df["subject_id"].to_numpy()
    candidatos = {
        "NEWS2 atual (linha de base)": None,
        "RF instante": FEATURES_INSTANTE,
        "RF instante + tendência": FEATURES_INSTANTE + FEATURES_TENDENCIA,
    }

    folds = []
    oof = {nome: np.full(len(df), np.nan) for nome in candidatos}
    for repeticao in range(n_repeats):
        cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed + repeticao)
        for idx_treino, idx_teste in cv.split(df, y, groups=grupos):
            linha = {"repeticao": repeticao}
            for nome, features in candidatos.items():
                if features is None:
                    pred = df["score"].to_numpy()[idx_teste].astype(float)
                else:
                    modelo = RandomForestClassifier(
                        n_estimators=300, min_samples_leaf=5, class_weight="balanced",
                        n_jobs=-1, random_state=seed,
                    )
                    modelo.fit(df.iloc[idx_treino][features], y[idx_treino])
                    pred = modelo.predict_proba(df.iloc[idx_teste][features])[:, 1]
                linha[f"{nome}|auroc"] = roc_auc_score(y[idx_teste], pred)
                linha[f"{nome}|auprc"] = average_precision_score(y[idx_teste], pred)
                if repeticao == 0:
                    oof[nome][idx_teste] = pred
            folds.append(linha)
    return y, pd.DataFrame(folds), oof, list(candidatos)


def tabela_markdown(folds: pd.DataFrame, nomes: list, prevalencia: float) -> str:
    linhas = [
        "| Preditor | AUROC | AUPRC |",
        "|---|---|---|",
    ]
    for nome in nomes:
        a, p = folds[f"{nome}|auroc"], folds[f"{nome}|auprc"]
        linhas.append(f"| {nome} | {a.mean():.3f} ± {a.std():.3f} | {p.mean():.3f} ± {p.std():.3f} |")
    linhas.append("")
    linhas.append(f"AUPRC de um preditor aleatório = prevalência do evento = {prevalencia:.3f}.")
    linhas.append("")
    linhas.append("| Comparação pareada (mesmos folds) | Δ AUROC | Folds em que o primeiro é melhor | Δ AUPRC |")
    linhas.append("|---|---|---|---|")
    pares = [(nomes[2], nomes[1]), (nomes[2], nomes[0]), (nomes[1], nomes[0])]
    for a, b in pares:
        da = folds[f"{a}|auroc"] - folds[f"{b}|auroc"]
        dp = folds[f"{a}|auprc"] - folds[f"{b}|auprc"]
        linhas.append(
            f"| {a} vs. {b} | {da.mean():+.3f} ± {da.std():.3f} | {(da > 0).sum()}/{len(da)} "
            f"| {dp.mean():+.3f} ± {dp.std():.3f} |"
        )
    return "\n".join(linhas) + "\n"


def salvar_curvas(y, oof, nomes, caminho):
    fig, (ax_roc, ax_pr) = plt.subplots(1, 2, figsize=(11, 4.4))
    cores = ["#718096", "#2b6cb0", "#c05621"]
    for nome, cor in zip(nomes, cores):
        mascara = ~np.isnan(oof[nome])
        fpr, tpr, _ = roc_curve(y[mascara], oof[nome][mascara])
        prec, rec, _ = precision_recall_curve(y[mascara], oof[nome][mascara])
        # A pontuacao NEWS2 e inteira e tem poucos limiares: marca os pontos de operacao reais.
        marcador = "o" if nome.startswith("NEWS2") else None
        ax_roc.plot(fpr, tpr, color=cor, marker=marcador, markersize=4,
                    label=f"{nome} (AUROC {roc_auc_score(y[mascara], oof[nome][mascara]):.2f})")
        # Em degraus, como no PrecisionRecallDisplay do scikit-learn: interpolar linearmente entre
        # pontos da curva precisao-recall superestima a area.
        ax_pr.plot(rec[:-1], prec[:-1], color=cor, drawstyle="steps-post", marker=marcador, markersize=4,
                   label=f"{nome} (AUPRC {average_precision_score(y[mascara], oof[nome][mascara]):.2f})")
    ax_roc.plot([0, 1], [0, 1], color="#cbd5e0", ls=":")
    ax_pr.axhline(y.mean(), color="#cbd5e0", ls=":")
    ax_roc.set(xlabel="1 - especificidade", ylabel="Sensibilidade", title="Curva ROC")
    ax_pr.set(xlabel="Sensibilidade (recall)", ylabel="Precisão", title="Curva precisão-recall")
    for ax in (ax_roc, ax_pr):
        ax.legend(fontsize=8, frameon=False, loc="lower right" if ax is ax_roc else "upper right")
    fig.suptitle("Alerta precoce: risco alto nas próximas horas (predições fora do fold)", fontsize=10)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Avalia o ganho da tendencia na predicao de piora.")
    parser.add_argument("--dataset", default="dataset_treino.csv")
    parser.add_argument("--horizonte-h", type=float, default=2.0, help="Horizonte de predicao em horas")
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--repeticoes", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-tabela", default="relatorio_alerta_precoce.md")
    parser.add_argument("--out-figura", default="relatorio_alerta_precoce.png")
    args = parser.parse_args()

    df = adicionar_tendencia(carregar(args.dataset))
    df = rotular_piora(df, args.horizonte_h)

    elegivel = (df["score"] < LIMIAR_RISCO_ALTO) & df["score_futuro_max"].notna()
    df = df[elegivel].reset_index(drop=True)
    y_total = (df["score_futuro_max"] >= LIMIAR_RISCO_ALTO)
    print(
        f"Janelas elegiveis (ainda sem risco alto e com ao menos uma janela nas proximas "
        f"{args.horizonte_h:g} h): {len(df)} de {df['subject_id'].nunique()} pacientes."
    )
    print(
        f"Evento (chega a risco alto em ate {args.horizonte_h:g} h): {y_total.sum()} janelas "
        f"({y_total.mean():.1%}), em {df.loc[y_total, 'subject_id'].nunique()} pacientes. "
        f"Com historico de ~1 h: {df['tem_historico_1h'].mean():.0%} das janelas."
    )

    y, folds, oof, nomes = avaliar(df, args.folds, args.repeticoes, args.seed)
    tabela = tabela_markdown(folds, nomes, y.mean())
    cabecalho = (
        f"Alerta precoce: prever risco alto (NEWS2 simplificado >= {LIMIAR_RISCO_ALTO}) nas próximas "
        f"{args.horizonte_h:g} h a partir de janelas ainda sem risco alto. {len(df)} janelas, "
        f"{df['subject_id'].nunique()} pacientes, prevalência {y.mean():.1%}. Validação cruzada agrupada por "
        f"paciente, {args.folds} folds x {args.repeticoes} repetições (média ± DP entre folds).\n\n"
    )
    with open(args.out_tabela, "w", encoding="utf-8") as f:
        f.write(cabecalho + tabela)
    print()
    print(tabela)

    salvar_curvas(y, oof, nomes, args.out_figura)

    modelo = RandomForestClassifier(n_estimators=300, min_samples_leaf=5, class_weight="balanced",
                                    n_jobs=-1, random_state=args.seed)
    modelo.fit(df[FEATURES_INSTANTE + FEATURES_TENDENCIA], y)
    importancias = pd.Series(modelo.feature_importances_, index=FEATURES_INSTANTE + FEATURES_TENDENCIA)
    print("Importancia das variaveis (RF instante + tendencia, treinado com todas as janelas):")
    print(importancias.sort_values(ascending=False).round(3).to_string())
    print(f"\nTabela salva em {args.out_tabela} e curvas em {args.out_figura}")


if __name__ == "__main__":
    main()
