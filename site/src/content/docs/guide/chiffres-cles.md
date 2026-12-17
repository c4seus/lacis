---
title: Lire les chiffres clés
description: "Lire le chiffre d'affaires et le résultat net d'une entreprise, par exercice, tels que le registre national les publie : leur provenance, leur absence et leurs limites."
---

Le registre national des entreprises publie, pour une partie des entreprises, leur chiffre d'affaires et leur résultat net, exercice par exercice. Lacis les lit dans la réponse du registre qui décrit l'entreprise, sans requête de plus. Ces chiffres sont un premier indice de la santé d'une entreprise : ils ne remplacent pas ses comptes annuels.

## Lire les chiffres d'une entreprise

Les chiffres d'une entreprise forment la section « Chiffres clés » de sa fiche, du dernier exercice au plus ancien. Chaque ligne donne :

- l'**exercice**, tel que le registre le nomme ;
- le **chiffre d'affaires**, en euros ;
- le **résultat net**, en euros, précédé du signe moins quand l'exercice se solde par une perte.

Quand le registre publie l'un des deux montants mais pas l'autre, la case manquante indique « Non publié ». Lacis ne calcule rien : les montants sont ceux de la source, arrondis à l'euro.

**Provenance**, sous le tableau, montre la réponse du registre dont viennent les chiffres, avec sa date de collecte et son empreinte SHA-256. **Réponse brute** affiche cette réponse, comme pour les autres [preuves](/lacis/guide/preuves/).

## Quand une entreprise ne publie aucun chiffre

Une entreprise lue dans le registre sans aucun chiffre affiche « Aucun chiffre publié dans le registre national. », avec la réponse qui l'établit. Les raisons peuvent être diverses : une entreprise sans obligation de dépôt, des comptes déposés sous le régime de la confidentialité, ou des comptes pas encore repris par la source. Lacis ne devine pas laquelle.

Une entreprise connue seulement comme dirigeante d'une autre n'a pas encore été lue dans le registre : sa fiche n'a pas de section « Chiffres clés ». [Étendez-la](/lacis/guide/extension/) pour lire ses chiffres.

## Les signaux tirés des chiffres

Deux [règles de signaux](/lacis/guide/signaux/#les-sept-règles) lisent ces chiffres : la chute du chiffre d'affaires d'un exercice au suivant et les pertes répétées. Elles ne se déclenchent qu'à partir de deux exercices consécutifs publiés.

## Les chiffres changent avec le registre

Les chiffres d'une entreprise sont ceux de la réponse la plus récente du registre qui la décrit. Une nouvelle extension, ou une recherche qui la retrouve, les remplace par ceux du registre à cette date. Un exercice n'apparaît qu'une fois ses comptes déposés et repris par la source, souvent plusieurs mois après sa clôture.

Les enquêtes créées avant Lacis 1.1.0 retrouvent leurs chiffres à leur ouverture : Lacis relit les réponses du registre qu'il a conservées.

## Dans le rapport

Le [rapport](/lacis/guide/exports/#le-rapport-markdown) a une section « Chiffres clés » : le tableau de chaque entreprise qui publie des chiffres, avec sa preuve, puis les entreprises qui n'en publient aucun et celles qui n'ont pas encore été lues dans le registre.
