/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** `http` to call the FastAPI backend; anything else uses the in-browser demo data. */
  readonly VITE_API_MODE?: string;
}
