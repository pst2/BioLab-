declare module "igv" {
  export interface ReferenceOptions {
    id?: string;
    fastaURL: string;
    indexURL?: string;
    indexed?: boolean;
  }

  export interface TrackOptions {
    type?: string;
    format?: string;
    url?: string;
    name?: string;
    height?: number;
    [key: string]: unknown;
  }

  export interface BrowserOptions {
    genome?: string;
    reference?: ReferenceOptions;
    locus?: string;
    tracks?: TrackOptions[];
    showIdeogram?: boolean;
    showNavigation?: boolean;
    showRuler?: boolean;
    [key: string]: unknown;
  }

  export interface Browser {
    removeAllTracks(): void;
    dispose?(): void;
    search(locus: string): Promise<void>;
  }

  export function createBrowser(
    container: HTMLElement,
    options: BrowserOptions
  ): Promise<Browser>;
}
