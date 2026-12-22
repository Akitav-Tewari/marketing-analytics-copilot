# Data

The two databases are built locally and are not committed. Each takes a few seconds.

```bash
python data/build_olist.py     # data/olist_funnel.duckdb, about 24 MB
python data/simulate_b2b.py    # data/b2b_marketing.duckdb, about 3 MB
```

## Olist marketing funnel (real, public)

Two datasets published by Olist on Kaggle under CC BY-NC-SA 4.0:

* [Marketing Funnel by Olist](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist): 8,000 marketing qualified leads (first contact June 2017 to May 2018) and the 842 that became sellers
* [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce): about 100,000 orders from September 2016 to October 2018

`build_olist.py` reads the CSV files from `data/raw/olist/`. Any that are missing are downloaded from a public GitHub mirror, and every file is checked against the SHA-256 hash of the original Kaggle file before it is used. If you prefer, download the two Kaggle zips yourself and unzip the CSV files into `data/raw/olist/`.

Tables keep Olist's names and columns. The review free text and the geolocation file are left out because no question uses them.

## Kestrel B2B marketing warehouse (simulated)

`simulate_b2b.py` generates a fictional B2B marketing warehouse with a fixed seed: 1,206 accounts, 9,046 contacts, 150 campaigns with weekly spend, touchpoints, leads, opportunities and daily web traffic from April 2023 to March 2026. Kestrel Power Systems is not a real company.

## Checking your build

`python -m eval.run_eval` records a fingerprint of each database in `eval/results/summary.json`. Builds that match the published results give:

| Database | Fingerprint |
|---|---|
| olist_funnel | c9947a8293dbe92e |
| b2b_marketing | 894d98377ba5ed99 |
