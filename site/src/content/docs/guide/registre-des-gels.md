---
title: Tenir à jour le registre des gels
description: "Télécharger et tenir à jour la copie locale du registre national des gels des avoirs de la DG Trésor : ce qu'il contient, sa mise à jour, ses pannes et ses limites."
---

La Direction générale du Trésor publie le registre national des gels des avoirs. Il recense les personnes, entités et navires visés par une mesure de gel des avoirs en vigueur en France, qu'elle soit décidée par l'Organisation des Nations unies, par l'Union européenne ou à titre national.

Lacis garde une copie de ce registre sur votre ordinateur. Il peut ainsi [vérifier vos enquêtes](/lacis/guide/gels-des-avoirs/) sans envoyer aucun nom à la DG Trésor : il télécharge le registre entier, puis le consulte localement.

## Mettre à jour le registre

Choisissez **Édition › Sources…**. La fenêtre « Sources » montre la copie locale du registre :

- sa date de publication par la DG Trésor, et depuis combien de jours elle date ;
- son nombre de fiches ;
- la date de son téléchargement et l'empreinte SHA-256 de la réponse conservée.

**Mettre à jour** demande d'abord à la DG Trésor la date de sa dernière publication. Si elle n'est pas plus récente que votre copie, Lacis s'arrête là et indique que le registre est à jour. Sinon, il télécharge la nouvelle publication, qui remplace l'ancienne.

Lacis ne met jamais le registre à jour de lui-même : il n'interroge la DG Trésor que quand vous le lui demandez. Le registre change souvent, parfois plusieurs fois par semaine. Mettez-le à jour avant de vérifier une enquête : chaque nouvelle publication est aussitôt comparée à l'enquête ouverte.

## Quand la DG Trésor ne répond pas

Le service de la DG Trésor est parfois indisponible. Une mise à jour qui échoue ne touche pas à votre copie : Lacis la garde et indique sa date de publication et son âge, pour que vous sachiez sur quelle version reposeront vos vérifications. Réessayez plus tard.

Une réponse illisible est traitée de la même façon : Lacis ne garde que des publications qu'il sait lire.

## Ce que le registre ne dit pas

- **Il ne couvre que les mesures en vigueur en France.** Les listes d'autres pays, comme celles des États-Unis ou du Royaume-Uni, ne sont pas reprises.
- **Il décrit les mesures à la date de sa publication.** Une mesure prise ou levée depuis votre dernière mise à jour n'apparaît pas dans votre copie.
- **Il ne prouve pas une identité.** Le registre donne des noms, et parfois des dates de naissance ou des nationalités : un homonyme n'est pas la personne visée. C'est pourquoi Lacis ne retient [aucune correspondance](/lacis/guide/gels-des-avoirs/) sans votre décision.

La copie du registre est commune à toutes vos enquêtes. Elle est rangée avec elles, dans le dossier de données de Lacis : voir la page [Vos données](/lacis/guide/donnees/#où-lacis-range-ce-quil-écrit).
