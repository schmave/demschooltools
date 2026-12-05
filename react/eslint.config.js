import js from "@eslint/js";
import importPlugin from "eslint-plugin-import";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";

export default [
  // Apply recommended rules from @eslint/js
  js.configs.recommended,

  {
    files: ["**/*.{js,jsx}"],
    plugins: {
      react,
      "react-hooks": reactHooks,
      import: importPlugin,
    },
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      parserOptions: {
        ecmaFeatures: {
          jsx: true,
        },
      },
      globals: {
        // Browser globals
        window: "readonly",
        document: "readonly",
        console: "readonly",
        fetch: "readonly",
        ResizeObserver: "readonly",
        setTimeout: "readonly",
        URL: "readonly",
      },
    },
    settings: {
      react: {
        version: "detect",
      },
    },
    rules: {
      // Apply React recommended rules
      ...react.configs.recommended.rules,

      // Apply React Hooks recommended rules
      ...reactHooks.configs.recommended.rules,

      "react/react-in-jsx-scope": "off", // Not needed with new JSX transform
      "react/prop-types": "off",

      // Additional helpful rules
      "no-unused-vars": [
        "warn",
        {
          argsIgnorePattern: "^_",
          varsIgnorePattern: "^_",
        },
      ],
      "no-console": ["warn", { allow: ["warn", "error"] }],

      // Import rules
      "import/no-extraneous-dependencies": [
        "error",
        {
          // Build tooling config files may import devDependencies.
          devDependencies: ["eslint.config.js", "vite.config.js"],
          optionalDependencies: false,
          peerDependencies: false,
        },
      ],
    },
  },
];
