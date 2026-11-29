# Catalog icons

Search results load small bundled SVG logos, never remote images. Devicon assets are distributed under the included MIT license; Simple Icons assets under included CC0 terms. `src/tidylinux/catalog/icons/sources.json` records each source URL and the SHA-256 of its exact vendored bytes. Both original license texts are shipped in source/wheel/RPM resources and RPM license documentation.

Sources: [Devicon](https://github.com/devicons/devicon), [Devicon MIT license](https://github.com/devicons/devicon/blob/master/LICENSE), [Simple Icons](https://github.com/simple-icons/simple-icons), [Simple Icons CC0 license](https://github.com/simple-icons/simple-icons/blob/develop/LICENSE.md). Brands and trademarks belong to their respective owners; displaying a logo does not imply publisher endorsement, verified packaging, or installation capability.

Most entries have recognizable brand logos. Git LFS uses the Git family logo and Toolbox the JetBrains vendor logo; Miniforge uses the conda-forge project mark. Ripgrep, jq, Meld and Antigravity currently use native symbolic fallbacks where a suitable redistributable asset was not included. No generated image is presented as an official logo. Logos have a small neutral backplate for contrast in light/dark mode; native symbolic icons retain theme colors.

Catalog metadata contains only a bounded local SVG basename. Validation rejects path traversal, oversized files, scripts, event handlers, foreign objects, entities/DTDs and external resource/style references. New icons require source/license review, attribution/checksum updates and tests. The runtime does not download icons or execute SVG scripts.
