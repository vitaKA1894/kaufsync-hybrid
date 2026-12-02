import { levenshteinDistance, searchTaxonomy, findTaxonomyItem, debounce } from './search.js';

// Setup mock for taxonomy.json since we use it directly in search.js
// We don't actually need to mock it if we are using ES modules in test, but
// we will just run this with basic node testing or vitest.

function runTests() {
    console.log("Running Levenshtein distance tests...");

    const assertEqual = (actual, expected, msg) => {
        if (actual !== expected) {
            throw new Error(`Test failed: ${msg}. Expected ${expected}, got ${actual}`);
        }
    }

    // Exact matches
    assertEqual(levenshteinDistance("test", "test"), 0, "Exact match");
    assertEqual(levenshteinDistance("", ""), 0, "Empty strings");

    // Substitutions
    assertEqual(levenshteinDistance("tomate", "tomta"), 2, "Substitution");
    assertEqual(levenshteinDistance("milch", "milhc"), 2, "Transposition");

    // Additions/Deletions
    assertEqual(levenshteinDistance("apfel", "apfe"), 1, "Deletion");
    assertEqual(levenshteinDistance("brot", "brott"), 1, "Addition");

    console.log("Levenshtein tests passed!");

    console.log("Running search algorithm tests...");

    // Threshold check (must be >= 3 chars)
    assertEqual(searchTaxonomy("").length, 0, "Query length < 1 should return 0 results");

    // Prefix match
    const milchResults = searchTaxonomy("Mil");
    if (milchResults.length === 0 || !milchResults.some(r => r.name.toLowerCase().includes("milch"))) {
         throw new Error("Search failed for prefix 'Mil'");
    }



    // Edge Cases
    assertEqual(searchTaxonomy(null).length, 0, "Null query should return 0 results");
    assertEqual(searchTaxonomy(undefined).length, 0, "Undefined query should return 0 results");
    assertEqual(searchTaxonomy("").length, 0, "Empty string query should return 0 results");



    // Case insensitivity
    const upperCaseResults = searchTaxonomy("MILCH");
    if (upperCaseResults.length === 0 || !upperCaseResults[0].name.toLowerCase().includes("milch")) {
         throw new Error("Case insensitivity search failed for 'MILCH'");
    }

    // Special characters
    assertEqual(searchTaxonomy("!!!").length, 0, "Special characters only query should return 0 results");

    // Exact alias match
    const aliasResults = searchTaxonomy("Frischhaltefolie");
    if (aliasResults.length === 0 || !(aliasResults.some(r => r.name === "Frischhaltefolie" || r.aliases.includes("Frischhaltefolie")))) {
         throw new Error("Exact alias search failed for 'Frischhaltefolie'");
    }

    // matchedAlias property injection test (only when resolved via alias)
    const matchedAliasTest = searchTaxonomy("Ültje Erdnussbutter");
    if (matchedAliasTest.length === 0 || matchedAliasTest[0].matchedAlias !== "Ültje Erdnussbutter") {
         throw new Error("matchedAlias property missing or incorrect. Expected 'Ültje Erdnussbutter', got '" + (matchedAliasTest[0] ? matchedAliasTest[0].matchedAlias : 'undefined') + "'");
    }

    // Exact/prefix name match must rank #1 and must NOT inject a random alias as tag
    const milchTop = searchTaxonomy("Milch");
    if (milchTop.length === 0 || milchTop[0].name !== "Milch" || milchTop[0].matchedAlias !== null) {
         throw new Error("Expected 'Milch' as top hit with matchedAlias=null, got: " + JSON.stringify(milchTop[0]));
    }

    // Short prefix "Ei" must rank "Eier" first instead of substring matches like Milchreis
    const eiResults = searchTaxonomy("Ei");
    if (eiResults.length === 0 || eiResults[0].name !== "Eier") {
         throw new Error("Expected 'Eier' first for query 'Ei', got: " + JSON.stringify(eiResults.map(r => r.name)));
    }

    // Umlaut-normalized ASCII queries must find umlaut articles cleanly
    const kaeseResults = searchTaxonomy("Kaese");
    if (kaeseResults.length === 0 || kaeseResults[0].name !== "Käse") {
         throw new Error("Expected 'Käse' first for ASCII query 'Kaese', got: " + JSON.stringify(kaeseResults.map(r => r.name)));
    }

    // Plant milk alias must resolve cleanly to Pflanzliche Milch without collision
    const haferResults = searchTaxonomy("Hafermilch");
    if (haferResults.length === 0 || haferResults[0].name !== "Pflanzliche Milch") {
         throw new Error("Expected 'Pflanzliche Milch' for 'Hafermilch', got: " + JSON.stringify(haferResults.map(r => r.name)));
    }

    // Direct O(1) lookup via findTaxonomyItem
    const directSpuel = findTaxonomyItem("Spülmaschinensalz");
    if (!directSpuel || directSpuel.category !== "Haushalt & Putzen") {
         throw new Error("Expected Spülmaschinensalz in Haushalt & Putzen");
    }
    const directAscii = findTaxonomyItem("Broetchen");
    if (!directAscii || directAscii.name !== "Brötchen") {
         throw new Error("Expected findTaxonomyItem('Broetchen') to resolve to 'Brötchen'");
    }

    // Schema v2: Brand lookup sets matchedAlias without polluting recipe aliases
    const brandSearch = searchTaxonomy("Weihenstephan");
    if (brandSearch.length === 0 || brandSearch[0].name !== "Milch" || brandSearch[0].matchedAlias !== "Weihenstephan") {
         throw new Error("Expected 'Weihenstephan' to match 'Milch' with matchedAlias='Weihenstephan', got: " + JSON.stringify(brandSearch[0]));
    }

    // Schema v2: searchKeywords find matching items at top without injecting keyword as tag
    const keywordSearch = searchTaxonomy("Putzen");
    if (
      keywordSearch.length === 0 ||
      keywordSearch[0].category !== "Haushalt & Putzen" ||
      !keywordSearch.slice(0, 5).every(r => r.matchedAlias === null)
    ) {
         throw new Error("Expected searchKeywords search 'Putzen' to rank cleaning items first without matchedAlias tag injection");
    }

    // Schema v2: Newly added staples & defaultUnit
    const cumin = findTaxonomyItem("Kreuzkümmel");
    if (!cumin || cumin.category !== "Öle, Saucen & Gewürze" || cumin.recipe?.pantryStaple !== "small_amounts") {
         throw new Error("Expected newly added Kreuzkümmel with pantryStaple='small_amounts'");
    }
    const jars = findTaxonomyItem("Schraubgläser");
    if (!jars || jars.category !== "Haushalt & Putzen" || jars.defaultUnit !== "Stk") {
         throw new Error("Expected newly added Schraubgläser in Haushalt & Putzen");
    }

    // Direct word/compound name matches must rank strictly above alias/keyword matches and exclude unrelated fuzzy hits
    const schinkenResults = searchTaxonomy("Schinken", 15);
    const schinkenNames = schinkenResults.map(r => r.name);
    for (const expectedTop of ["Kochschinken", "Rohschinken", "Bierschinken"]) {
      if (!schinkenNames.slice(0, 4).includes(expectedTop)) {
        throw new Error(`Expected '${expectedTop}' at top of 'Schinken' results, got: ${JSON.stringify(schinkenNames)}`);
      }
    }
    const speckIdx = schinkenNames.indexOf("Speck");
    if (speckIdx !== -1 && speckIdx < 3) {
      throw new Error(`Expected 'Speck' after direct Schinken name matches, got: ${JSON.stringify(schinkenNames)}`);
    }
    for (const forbidden of ["Artischocken", "Spülmaschinensalz", "Spülmaschinentabs", "Hähnchenschenkel"]) {
      if (schinkenNames.includes(forbidden)) {
        throw new Error(`Unexpected false positive '${forbidden}' for 'Schinken': ${JSON.stringify(schinkenNames)}`);
      }
    }

    // Close typo fallback still works
    const typoResults = searchTaxonomy("Kartofeln", 10);
    if (!typoResults.some(r => r.name === "Kartoffeln")) {
      throw new Error("Expected typo query 'Kartofeln' to match 'Kartoffeln'");
    }

    console.log("Search tests passed!");

    // Basic debounce test (synchronous check is hard without proper test runner,
    // but we just verify it returns a function)
    const dbFunc = debounce(() => {}, 250);
    assertEqual(typeof dbFunc, "function", "Debounce should return a function");

    console.log("All tests passed!");
}

runTests();
