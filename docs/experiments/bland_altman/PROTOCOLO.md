# Protocolo de validação dos sensores contra equipamento de referência

Este kit mede a concordância entre o protótipo (ESP32 + MAX30102 + DS18B20, firmware de `firmware/src/main.cpp`) e equipamentos de referência, usando a análise de Bland-Altman. É a validação apontada como pendente nas limitações do artigo (seção 10 do documento do sistema).

Arquivos:

- `bland_altman.py`: calcula viés, limites de concordância de 95% com intervalos de confiança, limites para medidas repetidas, viés proporcional, MAE e Arms, e gera um gráfico por sinal.
- `extrair_val.py`: lê o log serial do firmware e resume quanto tempo cada sinal ficou disponível.
- `coleta_modelo.csv`: formato da planilha de coleta.
- `dados_calibracao_ds18b20.csv` e `resultados_ds18b20/`: os 10 pares da calibração do DS18B20, analisados como exemplo (resultado no fim deste documento).

## O que esta validação mede, e o que ela não mede

A comparação com um oxímetro comercial mede concordância entre dois aparelhos, e não exatidão. A exatidão de um oxímetro de pulso é definida contra a saturação arterial (SaO2) medida em gasometria, em estudos de dessaturação controlada (ISO 80601-2-61). Isso está fora do alcance deste projeto. Como a referência também tem erro, as diferenças medidas somam o erro dos dois aparelhos.

Voluntários saudáveis em repouso ficam com SpO2 entre 95% e 100%. A coleta não vai dizer nada sobre o desempenho do MAX30102 em hipoxemia, que é justamente a faixa que importa para o alerta. Isso precisa constar no artigo como limitação.

A pigmentação da pele afeta a oximetria de pulso: oxímetros superestimam a saturação em pacientes negros (Sjoding et al., 2020). Registre o tom de pele de cada voluntário (escala de Monk ou de Fitzpatrick) para poder relatar a composição da amostra.

## Ética

Coleta com voluntários para publicação é pesquisa com seres humanos e precisa de aprovação de Comitê de Ética em Pesquisa (Plataforma Brasil, Resolução CNS 466/2012) e de termo de consentimento. Os dados ficam identificados só por código (P01, P02, ...), sem nome.

## Equipamento de referência

- SpO2 e frequência cardíaca: oxímetro de pulso com registro na ANVISA. Um monitor multiparamétrico hospitalar é melhor que um oxímetro de dedo doméstico.
- Temperatura: termômetro clínico digital axilar, o mesmo modelo usado na calibração do offset, se possível.

Anote modelo e exatidão declarada de cada referência. Elas entram no texto do artigo.

## Tamanho da amostra

A largura do intervalo de confiança dos limites de concordância depende do número de pares (Bland & Altman, 1999). Para pares independentes, a meia-largura do IC 95% de cada limite é cerca de:

| Pares | Meia-largura do IC, em desvios padrão das diferenças |
|---|---|
| 10 | 1,24 |
| 30 | 0,65 |
| 60 | 0,45 |
| 100 | 0,34 |

Com 10 pares e DP de 0,14 °C, como na calibração do DS18B20, cada limite tem incerteza de cerca de ±0,17 °C. Mire em pelo menos 10 voluntários com 3 pares cada, para cada sinal.

## Procedimento por voluntário

1. Registre código, faixa etária, tom de pele, presença de esmalte (remova antes) e se as mãos estão frias. Mão fria reduz a perfusão e piora o PPG.
2. Grave o firmware de produção e capture o serial durante toda a sessão:
   `pio device monitor -b 115200 | tee coleta_P01.log`
3. Voluntário sentado, 5 minutos em repouso, mãos apoiadas na altura do coração, sem falar nem mexer.
4. Posicione os sensores:
   - MAX30102 no indicador de uma mão, preso com fita de velcro sem apertar, e coberto contra luz ambiente.
   - Oxímetro de referência no indicador da outra mão.
   - DS18B20 e termômetro de referência na mesma axila, lado a lado, como na calibração. Braço encostado ao corpo.
5. Espere a temperatura estabilizar: nas linhas `VAL` do serial, o campo `estavel` passa a 1 (cerca de 10 s sem variação depois que o sensor aquece).
6. Momento repouso: faça 3 leituras com 1 minuto de intervalo. Em cada uma, alguém fala "agora", o outro anota o valor do oxímetro e do termômetro de referência naquele instante, e o horário. O valor do protótipo é o da linha `VAL` daquele instante.
7. Momento após esforço (opcional, amplia a faixa de FC): 2 minutos de step ou subida de escada, volta a sentar e repete o passo 6 logo em seguida. A FC muda rápido nessa fase, então a leitura dos dois aparelhos precisa ser simultânea.
8. Se o protótipo mostrar `null` no instante combinado, não invente o par. Anote como ausente: a taxa de leituras rejeitadas também é resultado.

## Planilha

Uma linha por par, no formato de `coleta_modelo.csv`:

```
sujeito,sinal,referencia,dispositivo,momento,observacao
P01,spo2,98,97,repouso-1,
P01,fc,72,74,repouso-1,
P01,temp,36.4,36.3,repouso-1,
```

`sinal` é `spo2`, `fc` ou `temp`. Para temperatura, `dispositivo` é a temperatura calibrada que o firmware publica (`temp_calibrada` na linha `VAL`).

O offset do DS18B20 foi calculado com dados do participante P01. Na validação, use voluntários que não entraram na calibração. Se for recalibrar com a coleta nova, calcule o offset com uma parte dos voluntários e valide com a outra, ou use `--offset-loo` com as leituras brutas.

## Análise

Os scripts usam numpy, pandas, scipy e matplotlib, que já vêm com as dependências do ml-api (`pip install -r ml-api/requirements.txt`).

```
python extrair_val.py coleta_P01.log --saida val_P01.csv
python bland_altman.py --csv coleta.csv --saida resultados/
```

`extrair_val.py` informa em que fração das publicações cada sinal teve leitura válida. Relate esse número junto com a concordância: um sensor que concorda bem, mas só entrega leitura em metade do tempo, tem outro tipo de problema.

`bland_altman.py` gera `resultados/resumo.md` e um gráfico por sinal. Com mais de um par por voluntário, ele calcula também os limites para medidas repetidas (Bland & Altman, 2007), que são os que valem para o artigo, porque pares do mesmo voluntário não são independentes.

Critérios de aceitação usados como referência (podem ser trocados com `--criterio sinal=valor`):

| Sinal | Critério | Origem |
|---|---|---|
| SpO2 | Arms ≤ 4 pontos percentuais | ISO 80601-2-61, que define a exatidão contra SaO2 |
| FC | toda diferença dentro de ±5 bpm ou ±10%, o que for maior | ANSI/AAMI EC13 |
| Temperatura | limites de concordância dentro de ±0,3 °C | erro máximo de laboratório da ISO 80601-2-56 |

Como a referência aqui é outro aparelho, e não o padrão-ouro de cada norma, atender ao critério significa que o protótipo concorda com a referência dentro da tolerância da norma. Não é uma certificação.

## Exemplo: os 10 pares da calibração do DS18B20

```
python bland_altman.py --csv dados_calibracao_ds18b20.csv --offset-loo --saida resultados_ds18b20
```

Com `--offset-loo`, cada ponto é corrigido com o offset calculado sem ele (leave-one-out). Assim o erro é medido fora dos pontos que definiram o offset. O MAE de 0,103 °C do `experimento_calibracao_ds18b20.txt` foi calculado nos mesmos pontos.

| Métrica | Valor |
|---|---|
| Pares (sujeitos) | 10 (1) |
| Viés [IC 95%] | +0,00 °C [-0,10; +0,10] |
| Limites de concordância 95% | -0,28 a +0,28 °C |
| MAE / Arms | 0,11 / 0,14 °C |
| Viés proporcional | inclinação -0,14, p = 0,15 |

Os limites ficam dentro de ±0,3 °C. Mas são 10 pares de uma única pessoa, numa faixa de 1,5 °C. O resultado vale como teste do procedimento e não generaliza para outros usuários.

## Referências

- Bland, J. M., & Altman, D. G. (1999). Measuring agreement in method comparison studies. Statistical Methods in Medical Research, 8(2), 135-160.
- Bland, J. M., & Altman, D. G. (2007). Agreement between methods of measurement with multiple observations per individual. Journal of Biopharmaceutical Statistics, 17(4), 571-582.
- Sjoding, M. W., Dickson, R. P., Iwashyna, T. J., Gay, S. E., & Valley, T. S. (2020). Racial bias in pulse oximetry measurement. New England Journal of Medicine, 383(25), 2477-2478.
- ISO 80601-2-61:2017. Particular requirements for basic safety and essential performance of pulse oximeter equipment.
- ISO 80601-2-56:2017. Particular requirements for basic safety and essential performance of clinical thermometers for body temperature measurement.
- ANSI/AAMI EC13:2002. Cardiac monitors, heart rate meters, and alarms.
