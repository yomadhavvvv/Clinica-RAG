# Publish ClinicaRAG for ₹0

Use a dedicated Free workspace on Render, a dedicated Free project on Neon, and the provider-assigned HTTPS address. This setup requires no payment method, custom domain, persistent disk, or inference API. If a dashboard requires a payment method or displays a paid or trial plan, stop before creating that resource.

## 1. Connect the deployment branch

The deployment branch is based on your existing GitHub repository's `restore-zip-project-structure` branch, which has the directory layout needed for Docker. Use `deploy/zero-cost` in Render.

If the deployment branch has not been pushed yet, download `ClinicaRAG-deploy.bundle` and run these commands from the folder where you saved it. GitHub will authenticate the push using your Git credentials.

```sh
git clone -b deploy/zero-cost ClinicaRAG-deploy.bundle Clinica-RAG
cd Clinica-RAG
git remote set-url origin https://github.com/yomadhavvvv/Clinica-RAG.git
git push -u origin deploy/zero-cost
```

The Docker context includes only application code, the synthetic sample, and dependencies, so it excludes the repository's handbook and notebook.

## 2. Create the Neon database

1. In [Neon](https://console.neon.tech/), create a **Free** project and an empty database for this demo. Choose the closest practical region to the Render service. Keep autosuspend enabled. Use a separate project from any private copy of ClinicaRAG.
2. In the Neon SQL Editor, select the demo database and run:

   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   SELECT extversion FROM pg_extension WHERE extname = 'vector';
   ```

   Check for pgvector **0.8 or newer**. The app uses iterative HNSW search and creates its tables at startup. Use a database role permitted to create the schema objects.
3. In **Connect**, copy the **direct** connection string with TLS. Change the scheme from `postgresql://` to `postgresql+psycopg://`. Preserve the provider-supplied query parameters, including `sslmode=require`, and any percentage encoding. Save this value only in Render as `DATABASE_URL`.

The Free plan documents compute and storage quotas. Keep local backups of anything worth preserving. The public demo should contain only disposable synthetic material. [Neon pricing](https://neon.com/pricing) · [pgvector for Neon](https://neon.com/docs/extensions/pgvector)

## 3. Create the Render service

1. In [Render](https://dashboard.render.com/), choose **New → Web Service** and connect the GitHub repository. Select the `deploy/zero-cost` branch.
2. Set the runtime to **Docker**, leave Root Directory blank, and set **Dockerfile Path** to `./deploy/Dockerfile` with build context `.`. Choose **Free** and keep auto-deploy disabled until you have checked the live site.
3. Add `DATABASE_URL` from step 2 and set `LLM_PROVIDERS=none`. Set the health check path to `/healthz`. The included `render.yaml` specifies the same settings if you use a Blueprint.
4. Deploy and wait for the service to finish building. Use its `onrender.com` HTTPS address. Ensure the workspace has no payment method and the service overview shows the Free plan.

The first build downloads and checks the MiniLM files. At runtime the server embeds text locally. The free service can sleep after 15 minutes of inactivity, and a cold request can take roughly a minute. Render can suspend service or builds when included allowances run out. [Render free services](https://render.com/docs/free) · [Render setup](https://render.com/docs/your-first-deploy)

## 4. Verify the public URL

1. From a private browser window signed out of the hosting dashboards, open the URL. Create a disposable account using a unique demo password.
2. Select **Try the test PDF** in an empty chat. Once the PDF is indexed, the question box rotates through ten evaluation prompts. Select **Ask** to submit the one currently shown or type your own. For a known answer, ask for the recorded age and weight and open the citation to check the 46 years and 68 kg values.
3. Ask **Who won the FIFA World Cup in 2018?** The sample gives no support for that answer. Confirm that the app declines. Refresh and verify the chat persists. Sign out and confirm an unsigned request cannot read the workspace. Sign back in and delete the sample. Use a second test account to verify that the first account's data is absent.
4. If generation is enabled, check the answer label for the provider that produced it. **From document evidence** means the app answered directly from a passage. **Answer model unavailable** means generation failed and the app fell back to document excerpts.

The public image limits files to 2 MB each and five documents per account. PDFs can be up to 10 pages with up to three scanned pages. The image includes English OCR at reduced resolution with a per-page time limit. There is a 50,000-character extracted-text limit and a shared write/request budget for the small host. Demo sessions expire after 24 hours. The full local Compose stack supports larger documents and higher-resolution OCR.

## 5. Optional generated answers

The default returns cited excerpts and incurs no AI API usage. The public image uses a similarity cutoff of 0.40. When a lower-scoring passage contains the question's key terms, the app can quote it directly. PostgreSQL builds the keyword index on startup from stored text, including existing uploads. The hosted image includes the existing Groq adapter. Enable it only after confirming a **dedicated Groq Free organization** has no payment method or trial and its account-specific limits list the model. Never upgrade to access a model. Keep the key in Render's environment settings. Set `LLM_PROVIDERS=groq`, `GROQ_MODEL=openai/gpt-oss-120b`, and `GROQ_API_KEY`. Redeploy and verify step 4. If the plan or quota is unavailable, leave generation disabled.

Generation sends the question and retrieved excerpts to Groq. The public site is a software demonstration for synthetic inputs. Gemini remains available through the original local stack. [Groq Free limits](https://console.groq.com/docs/rate-limits) · [Groq billing](https://console.groq.com/docs/billing-faqs)

Once the external checks pass, add the verified URL to the top of the repository README and your portfolio. Describe the live answer mode explicitly and suggest the sample question so reviewers can reproduce the result.
