# Frontend

Next.js, React, and TypeScript frontend for the Enterprise RAG Platform ingestion test page.

The home page provides a ChatGPT-style file upload and extraction-result screen. It uses
`/api/backend/v1/ingestion/upload` to persist the upload and
`/api/backend/v1/ingestion/parse-preview` to run Module 4 parsing synchronously.

Start the services:

```powershell
python -m uvicorn enterprise_rag_api.main:app --host 127.0.0.1 --port 8000
cd frontend
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000`, then upload `samples/module4_sample.pdf`.

Results appear below the upload composer: extraction status, parser, page count, element/table counts,
document and ingestion job IDs, warnings, structured tables, and extracted text.

The API documentation is available at `http://127.0.0.1:8000/docs`.

Run `npm run dev` to start the development server. Use `npm run lint` and `npm run build` for validation.
