# Multi-Agent Dev Squad

AD 331 Week 7 project. A Streamlit app runs a Spec → Coder → QA workflow, shows each pytest result, and retries failed attempts up to a total of four.

## Run locally

From the repository root, use Python 3.11 and [uv](https://docs.astral.sh/uv/). To make live model calls, copy the placeholder settings in [`.env.example`](.env.example) into a local `.env` and set `OPENAI_API_KEY`. The Step 5 test suite does not need a key.

```sh
uv sync --locked --python 3.11
uv run pytest -v
uv run streamlit run src/app.py
```

## Step 6, Option B — Streamlit Community Cloud

1. Push the project to a GitHub repository that Community Cloud can access. Include [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock): [Community Cloud supports the root uv lockfile](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies), which already includes Streamlit, the model and graph libraries, and pytest. Pytest is a runtime dependency because QA launches it in a subprocess. No separate requirements file is needed.
2. In [Streamlit Community Cloud](https://share.streamlit.io/), choose the repository and branch, and set the **Main file path** to `src/app.py`. In **Advanced settings**, select **Python 3.11**.
3. In **Advanced settings → Secrets**, enter the following as a top-level TOML key, replacing the placeholder with your key. [Top-level secrets are exposed as environment variables](https://docs.streamlit.io/develop/concepts/connections/secrets-management). Do not commit the real key, a local `.env`, or a Streamlit secrets file.

   ```toml
   OPENAI_API_KEY = "replace-with-your-key"
   ```

4. Save the settings and deploy. Use a private app shared only with trusted reviewers: the runner excludes the API key from the pytest subprocess environment, but generated code still has the app process user's filesystem and network permissions. Its temporary directory is not a security boundary.

### Verify the hosted demo

1. Select **Load Token Bucket example** and leave the request unchanged. Turn on **Inject a first-attempt bug** and select **Run Squad**.
2. Follow the Spec → Coder → QA timeline. Open Attempt 1's **QA Console** and confirm pytest rejected the injected behavior. If the implementation reaches the fixed concurrency assertion, it reports 100 successful requests instead of 10.
3. Check that Attempt 1 stays visible after a retry. Confirm **CONVERGED (ALL TESTS PASS)** only when both the fixed acceptance suite and the generated tests pass. If they never pass together, the app shows **TERMINATED (MAX CYCLES)** after attempt 4. A live model run is not guaranteed to converge.
