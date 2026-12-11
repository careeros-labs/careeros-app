# Run CareerOS with a free model on your Mac

CareerOS can write and check your tailored resume and cover letter with a free model that runs on your own Mac. No Claude key, no cost, and the text never leaves your Mac. It is slower and less careful than Claude. CareerOS still checks every line against your resume, so invented facts are dropped.

## What you need
An Apple Silicon Mac with 16 GB memory and about 10 GB of free disk space.

## Steps (once)
1. Install Ollama from https://ollama.com/download (it is free). Open it once.
2. In Terminal, download the model (about 6.6 GB):
   `ollama pull qwen3.5:9b`
   If the Mac feels slow, use the smaller one instead (about 3.3 GB): `ollama pull qwen3.5:4b`
3. Add these 3 lines to the API's `.env` file (or set them where you start the API and the worker):
   ```
   CAREEROS_AI_PROVIDER=local
   CAREEROS_LOCAL_AI_URL=http://127.0.0.1:11434
   CAREEROS_LOCAL_AI_MODEL=qwen3.5:9b
   ```
4. Restart the API and the worker.
5. Open Settings. The "AI use" part shows `AI: free model on this Mac (qwen3.5:9b) (reachable)`. If it says "not reachable", Ollama is not running: open the Ollama app.

To go back to Claude, set `CAREEROS_AI_PROVIDER=anthropic` (or delete the line) and restart.

## What to expect
- One tailored resume takes a few minutes (two model calls). Only one call runs at a time, so the Mac stays usable.
- Sometimes the model gives a broken answer. CareerOS asks once more, then stops with "Local AI could not produce a valid answer". Nothing is saved. Try again.
- If Ollama is off you see "The free model on this Mac did not answer. Is Ollama running?"
- The same limits apply as with Claude (runs per day and per month, and the Pause switch).
- Remote OK jobs are never sent to any AI, the local one included.
- The address must be this Mac (127.0.0.1 or localhost). Anything else is refused at start.

## Check the quality
With the model installed: `make local-ai-quality` tailors 10 made-up resumes and prints how many answers were valid, how many edits the safety check kept, and how many it blocked as invented. It uses fake data only.
