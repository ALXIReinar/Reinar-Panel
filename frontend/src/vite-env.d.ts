/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_SUB_DOMAIN?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
