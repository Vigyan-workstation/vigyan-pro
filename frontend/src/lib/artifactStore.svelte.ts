// Vigyan Pro — Sovereign Artifact & Non-Blocking Action Store (Svelte 5 Runes)
// Powers the Split-Pane Canvas, Artifact Versioning, Live Preview, and Compute Re-run.

export interface ArtifactVersion {
  version: number;
  label: string;
  content: string;
  latexSource?: string;
  code?: string;
  sympyResidual?: string;
  timestamp: number;
}

export interface Artifact {
  id: string;
  title: string;
  type: "derivation" | "latex" | "circuit" | "diff" | "html" | "svg" | "plotly" | "3d" | "python";
  content: string; // KaTeX markdown, HTML, SVG, or Plotly content
  latexSource?: string; // Compilable Overleaf LaTeX source
  code?: string; // Executable Python source for Compute tab
  diffBefore?: string; // Pre-revision content
  diffAfter?: string; // Post-revision content
  sympyResidual?: string; // CAS residual verification (e.g. "0.000e+00")
  verified?: boolean; // True only when a signed derivation receipt exists
  receiptStatus?: "verified" | "unverified" | "unable_to_check";
  receiptMeta?: any;
  version?: number;
  versions?: ArtifactVersion[];
  createdAt: number;
}

export interface ActionButton {
  label: string;
  primary?: boolean;
  onClick: () => void;
}

export interface DockedCard {
  id: string;
  type: "sympy" | "artifact" | "param";
  title: string;
  badge?: string;
  description: string;
  actions: ActionButton[];
}

export type ArtifactTab = "derivation" | "preview" | "compute" | "overleaf" | "diff";

class ArtifactStore {
  activeArtifact = $state<Artifact | null>(null);
  artifacts = $state<Artifact[]>([]);
  dockedCard = $state<DockedCard | null>(null);
  activeTab = $state<ArtifactTab>("derivation");

  openArtifact(art: Artifact, initialTab?: ArtifactTab) {
    const existingIdx = this.artifacts.findIndex((a) => a.id === art.id);
    if (existingIdx !== -1) {
      const existing = this.artifacts[existingIdx];
      const prevVersions = existing.versions && existing.versions.length > 0
        ? [...existing.versions]
        : [{
            version: 1,
            label: "v1",
            content: existing.content,
            latexSource: existing.latexSource,
            code: existing.code,
            sympyResidual: existing.sympyResidual,
            timestamp: existing.createdAt,
          }];

      const lastVer = prevVersions[prevVersions.length - 1];
      const contentChanged =
        art.content !== lastVer.content ||
        (art.code && art.code !== lastVer.code) ||
        (art.latexSource && art.latexSource !== lastVer.latexSource);

      let nextVersions = prevVersions;
      let nextVersionNum = lastVer.version;
      let diffBefore = existing.diffBefore ?? lastVer.content;
      let diffAfter = existing.diffAfter ?? art.content;

      if (contentChanged) {
        nextVersionNum = lastVer.version + 1;
        nextVersions = [
          ...prevVersions,
          {
            version: nextVersionNum,
            label: `v${nextVersionNum}`,
            content: art.content,
            latexSource: art.latexSource,
            code: art.code,
            sympyResidual: art.sympyResidual,
            timestamp: Date.now(),
          },
        ];
        diffBefore = lastVer.content;
        diffAfter = art.content;
      }

      const updated: Artifact = {
        ...existing,
        ...art,
        version: nextVersionNum,
        versions: nextVersions,
        diffBefore,
        diffAfter,
      };
      this.artifacts[existingIdx] = updated;
      this.activeArtifact = updated;
    } else {
      const seeded: Artifact = {
        ...art,
        version: art.version ?? 1,
        versions: art.versions && art.versions.length > 0
          ? art.versions
          : [{
              version: 1,
              label: "v1",
              content: art.content,
              latexSource: art.latexSource,
              code: art.code,
              sympyResidual: art.sympyResidual,
              timestamp: art.createdAt || Date.now(),
            }],
      };
      this.artifacts.push(seeded);
      this.activeArtifact = seeded;
    }

    if (initialTab) {
      this.activeTab = initialTab;
    } else if (art.type === "html" || art.type === "svg" || art.type === "plotly" || art.type === "3d") {
      this.activeTab = "preview";
    } else if (art.type === "python") {
      this.activeTab = "compute";
    } else {
      this.activeTab = "derivation";
    }
  }

  addVersion(
    id: string,
    nextContent: string,
    opts?: { label?: string; code?: string; latexSource?: string; sympyResidual?: string }
  ) {
    const idx = this.artifacts.findIndex((a) => a.id === id);
    if (idx === -1) return;
    const existing = this.artifacts[idx];
    const prevVersions = existing.versions && existing.versions.length > 0
      ? [...existing.versions]
      : [{
          version: 1,
          label: "v1",
          content: existing.content,
          latexSource: existing.latexSource,
          code: existing.code,
          sympyResidual: existing.sympyResidual,
          timestamp: existing.createdAt,
        }];
    const lastVer = prevVersions[prevVersions.length - 1];
    const nextNum = lastVer.version + 1;
    const newVer: ArtifactVersion = {
      version: nextNum,
      label: opts?.label || `v${nextNum}`,
      content: nextContent,
      latexSource: opts?.latexSource ?? existing.latexSource,
      code: opts?.code ?? existing.code,
      sympyResidual: opts?.sympyResidual ?? existing.sympyResidual,
      timestamp: Date.now(),
    };
    const updated: Artifact = {
      ...existing,
      content: nextContent,
      code: newVer.code,
      latexSource: newVer.latexSource,
      sympyResidual: newVer.sympyResidual,
      diffBefore: lastVer.content,
      diffAfter: nextContent,
      version: nextNum,
      versions: [...prevVersions, newVer],
    };
    this.artifacts[idx] = updated;
    if (this.activeArtifact?.id === id) {
      this.activeArtifact = updated;
    }
  }

  closeArtifact() {
    this.activeArtifact = null;
  }

  setDockedCard(card: DockedCard | null) {
    this.dockedCard = card;
  }

  dismissDockedCard() {
    this.dockedCard = null;
  }
}

export const artifactStore = new ArtifactStore();
