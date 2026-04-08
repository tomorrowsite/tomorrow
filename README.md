# Tomorrow Soccer Prediction Site

Run locally:

```bash
pip install -r requirements.txt
python app.py
```

Deployment:

- `Procfile` is included for Gunicorn.
- `runtime.txt` pins Python 3.11.9.
- Set `SPORTSDB_API_KEY` only if you have a premium key. The free test key `123` is the default.
- `BETTING_REDIRECT_URL` can be set to your external betting destination.
