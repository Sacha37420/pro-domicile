import { Component, input } from '@angular/core';
import { Avis } from './avis';

/** Échec partiel (email non envoyé…) : la raison, et le lien pour corriger quand il y en a un. */
@Component({
  selector: 'app-avis',
  standalone: true,
  template: `
@if (avis(); as a) {
  <div class="avis" role="alert">
    <p>{{ a.texte }}</p>
    @if (a.lien; as l) { <a [href]="l.href" target="_blank" rel="noopener">{{ l.libelle }}</a> }
  </div>
}`,
  styles: [`
.avis { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-4); margin: var(--space-3) 0;
        padding: var(--space-3) var(--space-4); background: var(--danger-tint); color: var(--text);
        border: 1px solid var(--danger); border-radius: var(--radius-md); font-size: var(--text-sm); }
.avis p { margin: 0; flex: 1 1 16rem; }
.avis a { display: inline-flex; align-items: center; min-height: 44px; min-width: 44px; color: var(--accent); font-weight: 600;
          text-decoration: underline; }
`],
})
export class AvisComponent {
  readonly avis = input<Avis | null>(null);
}
