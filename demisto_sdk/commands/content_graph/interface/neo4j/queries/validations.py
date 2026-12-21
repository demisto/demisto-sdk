from typing import Dict, List, Optional, Tuple

from more_itertools import first
from neo4j import Transaction, graph

from demisto_sdk.commands.common.constants import (
    DEFAULT_CONTENT_ITEM_FROM_VERSION,
    GENERAL_DEFAULT_FROMVERSION,
    MarketplaceVersions,
    PlatformSupportedModules,
)
from demisto_sdk.commands.common.tools import replace_alert_to_incident
from demisto_sdk.commands.content_graph.common import (
    ContentType,
    Neo4jRelationshipResult,
    RelationshipType,
)
from demisto_sdk.commands.content_graph.interface.neo4j.queries.common import (
    is_target_available,
    run_query,
    versioned,
)


def validate_unknown_content(tx: Transaction, file_paths: List[str]):
    """Query graph to return all ids used in the provided files that are missing from the repo.

    Args:
        tx: The Transaction to contact the graph with.
        file_paths: The file paths to check
    Return:
        All content ids used in the provided file paths that are missing from the repo.
    """
    query = f"""// Returns USES relationships to content items not in the repository
        MATCH (content_item_from{{deprecated: false}})-[r:{RelationshipType.USES}]->(n{{not_in_repository: true}})
        {f'WHERE content_item_from.path in {file_paths}' if file_paths else ''}
        RETURN content_item_from, collect(r) as relationships, collect(n) as nodes_to
        """
    return {
        item.get("content_item_from").element_id: Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def validate_fromversion(
    tx: Transaction, file_paths: List[str], for_supported_versions: bool
):
    op = ">=" if for_supported_versions else "<"
    query = f"""// Returning all the USES relationships with where the target's fromversion is higher than the source's
MATCH (content_item_from{{deprecated: false, is_test: false}})-[r:{RelationshipType.USES}{{mandatorily:true}}]->(n)
WHERE {versioned('content_item_from.fromversion')} < {versioned('n.fromversion')}
AND {versioned('n.fromversion')} {op} {versioned(GENERAL_DEFAULT_FROMVERSION)}
AND n.fromversion <> "{DEFAULT_CONTENT_ITEM_FROM_VERSION}"  // skips types with no "fromversion"
"""
    if file_paths:
        query += (
            f"AND (content_item_from.path in {file_paths} OR n.path in {file_paths})"
        )
    query += f"""
OPTIONAL MATCH (n2{{object_id: n.object_id, content_type: n.content_type}})
WHERE elementId(n) <> elementId(n2)
AND {versioned('content_item_from.fromversion')} >= {versioned('n2.fromversion')}

WITH content_item_from, r, n, n2
WHERE NOT exists((content_item_from)-[:{RelationshipType.USES}{{mandatorily:true}}]->(n2))
RETURN content_item_from, collect(r) as relationships, collect(n) as nodes_to"""
    return {
        item.get("content_item_from").element_id: Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def validate_toversion(
    tx: Transaction, file_paths: List[str], for_supported_versions: bool
):
    op = ">=" if for_supported_versions else "<"
    query = f"""// Returning all the USES relationships with where the target's toversion is lower than the source's
MATCH (content_item_from{{deprecated: false}})-[r:{RelationshipType.USES}{{mandatorily:true}}]->(n)
WHERE {versioned('content_item_from.toversion')} > {versioned('n.toversion')}
AND {versioned('content_item_from.toversion')} {op} {versioned(GENERAL_DEFAULT_FROMVERSION)}
"""
    if file_paths:
        query += (
            f"AND (content_item_from.path in {file_paths} OR n.path in {file_paths})"
        )
    query += f"""
OPTIONAL MATCH (n2{{object_id: n.object_id, content_type: n.content_type}})
WHERE elementId(n) <> elementId(n2)
AND {versioned('content_item_from.toversion')} <= {versioned('n2.toversion')}

WITH content_item_from, r, n, n2
WHERE NOT exists((content_item_from)-[:{RelationshipType.USES}{{mandatorily:true}}]->(n2))
RETURN content_item_from, collect(r) as relationships, collect(n) as nodes_to"""
    return {
        item.get("content_item_from").element_id: Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def get_items_using_deprecated(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[graph.Node]]]:
    return get_items_using_deprecated_commands(
        tx, file_paths
    ) + get_items_using_deprecated_content_items(tx, file_paths)


def get_items_using_deprecated_commands(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[graph.Node]]]:
    """
    Retrieves non-deprecated content items that are using deprecated commands.

    This function queries the Neo4j graph database to find relationships where a non-deprecated
    content item (`p`) uses a command (`c`) that is marked as deprecated (`deprecated: true`).
    It also ensures that the deprecated command is not also provided by a non-deprecated integration.
    Results can be filtered by specific file paths.

    Args:
        tx (Transaction): The Neo4j transaction object to execute the query within.
        file_paths (List[str]): A list of file paths to filter the results. If the list is empty,
                                 no file path filtering is applied.

    Returns:
        List[Tuple[str, List[graph.Node]]]: A list of tuples, where each tuple contains:
                                            - The object ID of the deprecated command (str).
                                            - A list of Neo4j graph nodes representing the
                                              content item objects that use the deprecated command.
    """
    # find items for both sides of the relationship where a non-deprecated item uses deprecated item.
    files_filter = (
        f"AND p.path IN {file_paths} OR c.path IN {file_paths}" if file_paths else ""
    )

    command_query = f"""// Returning all the items which using deprecated commands
MATCH (p{{deprecated: false}})-[:USES]->(c:Command)<-[:HAS_COMMAND{{deprecated: true}}]-(i:Integration) WHERE NOT p.is_test
OPTIONAL MATCH (i2:Integration)-[:HAS_COMMAND{{deprecated: false}}]->(c)
WHERE elementId(i) <> elementId(i2)
WITH p, c, i2
WHERE i2 IS NULL
{files_filter}
RETURN c.object_id AS deprecated_command, collect(p) AS object_using_deprecated"""
    return [
        (
            item.get("deprecated_command"),
            item.get("object_using_deprecated"),
        )
        for item in run_query(tx, command_query)
    ]


def get_items_using_deprecated_content_items(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[graph.Node]]]:
    """
    Retrieves non-deprecated items that are using other deprecated content items.

    This function queries the Neo4j graph database to find relationships where a non-deprecated
    content item (`p`) uses another content item (`d`) that is marked as deprecated (`deprecated: true`).
    It specifically excludes cases where the 'USES' relationship is to a command, as commands are handled
    by a dedicated query. Results can be filtered by specific file paths.

    Args:
        tx (Transaction): The Neo4j transaction object to execute the query within.
        file_paths (List[str]): A list of file paths to filter the results. If the list is empty,
                                 no file path filtering is applied.

    Returns:
        List[Tuple[str, List[graph.Node]]]: A list of tuples, where each tuple contains:
                                            - The object ID of the deprecated content item (str).
                                            - A list of Neo4j graph nodes representing the
                                              content item objects that use the deprecated content item.
    """
    # find items for both sides of the relationship where a non-deprecated item uses deprecated item.
    files_filter = (
        f"AND p.path IN {file_paths} OR d.path IN {file_paths}" if file_paths else ""
    )

    query = f"""
    MATCH (p{{deprecated: false}})-[:USES]->(d{{deprecated: true}}) WHERE not p.is_test
// be sure the USES relationship is not because a command, as commands has dedicated query
OPTIONAL MATCH (p)-[:USES]->(c1:Command)<-[:HAS_COMMAND]-(d)
WITH p, d, c1
WHERE c1 IS NULL
{files_filter}
RETURN d.object_id AS deprecated_content, collect(p) AS object_using_deprecated
    """
    return [
        (
            item.get("deprecated_content"),
            item.get("object_using_deprecated"),
        )
        for item in run_query(tx, query)
    ]


def validate_marketplaces(tx: Transaction, pack_ids: List[str]):
    query = f"""// Returns all the USES relationships with where the target's marketplaces doesn't include all of the source's marketplaces
MATCH
(p1)<-[:{RelationshipType.IN_PACK}]-(content_item_from{{deprecated: false}})
    -[r:{RelationshipType.USES}{{mandatorily:true}}]->
        (n)-[:{RelationshipType.IN_PACK}]->(p2)
WHERE not content_item_from.is_test
AND not all(elem IN content_item_from.marketplaces WHERE elem IN n.marketplaces)
"""
    if pack_ids:
        query += f"AND (p1.object_id in {pack_ids} OR p2.object_id in {pack_ids})"
    query += f"""
OPTIONAL MATCH (n2{{object_id: n.object_id, content_type: n.content_type}})
WHERE not content_item_from.is_test
AND elementId(n) <> elementId(n2)
AND all(elem IN content_item_from.marketplaces WHERE elem IN n2.marketplaces)

WITH content_item_from, r, n, n2
WHERE NOT exists((content_item_from)-[:{RelationshipType.USES}{{mandatorily:true}}]->(n2))
RETURN content_item_from, collect(r) as relationships, collect(n) as nodes_to
"""
    return {
        item.get("content_item_from").element_id: Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def validate_multiple_packs_with_same_display_name(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[str]]]:
    query = f"""// Returns all the packs that have the same name but different id
MATCH (a:{ContentType.PACK}), (b:{ContentType.PACK})
WHERE a.name = b.name
"""
    if file_paths:
        query += f"AND a.path in {file_paths}"
    query += """
AND elementId(a) <> elementId(b)
RETURN a.object_id AS a_object_id, collect(b.object_id) AS b_object_ids
"""
    return [
        (item.get("a_object_id"), item.get("b_object_ids"))
        for item in run_query(tx, query)
    ]


def _validate_duplicate_agentix_action_field(
    tx: Transaction, file_paths: List[str], field_name: str
) -> List[Tuple[str, List[str]]]:
    """Generic validator for duplicate Agentix Action fields.

    Args:
        tx: The Neo4j transaction object.
        file_paths: List of file paths to filter results.
        field_name: The field to check for duplicates ('name' or 'display').

    Returns:
        List of tuples (action_id, list_of_duplicate_ids).
    """
    query = f"""// Returns Agentix Actions with duplicate {field_name}
MATCH (a:{ContentType.AGENTIX_ACTION}), (b:{ContentType.AGENTIX_ACTION})
WHERE a.{field_name} = b.{field_name}
AND NOT coalesce(a.not_in_repository, false)
AND NOT coalesce(b.not_in_repository, false)
AND {is_target_available('a', 'b')}
"""
    if file_paths:
        query += f"AND a.path in {file_paths}"
    query += """
AND a.object_id <> b.object_id
RETURN a.object_id AS a_object_id, collect(b.object_id) AS b_object_ids
"""
    return [
        (item.get("a_object_id"), item.get("b_object_ids"))
        for item in run_query(tx, query)
    ]


def validate_multiple_agentix_actions_with_same_display_name(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[str]]]:
    """Query graph to return Agentix Actions with duplicate display names."""
    return _validate_duplicate_agentix_action_field(tx, file_paths, "display_name")


def validate_multiple_agentix_actions_with_same_name(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[str, List[str]]]:
    """Query graph to return Agentix Actions with duplicate names."""
    return _validate_duplicate_agentix_action_field(tx, file_paths, "name")


def validate_multiple_script_with_same_name(
    tx: Transaction, file_paths: List[str]
) -> Dict[str, str]:
    query = f"""// Returns all scripts that have the word 'alert' in their name
MATCH (a:{ContentType.SCRIPT})
WHERE toLower(a.name) contains "alert"
AND 'marketplacev2' IN a.marketplaces
"""
    if file_paths:
        query += f"AND a.path in {file_paths}"
    query += """
    RETURN a.name AS a_name, a.path AS a_path
    """

    content_item_names_and_paths = {
        # replace the name of the script.
        replace_alert_to_incident(item["a_name"]): item["a_path"]
        for item in run_query(tx, query)
    }

    query = f"""// Returns script names if they match the replaced name
MATCH (b:{ContentType.SCRIPT})
WHERE b.name in {list(content_item_names_and_paths.keys())}
AND NOT 'script-name-incident-to-alert' IN b.skip_prepare
AND '{MarketplaceVersions.MarketplaceV2}' IN b.marketplaces
RETURN b.name AS b_name
"""
    return {
        item["b_name"]: content_item_names_and_paths[item["b_name"]]
        for item in run_query(tx, query)
    }


def validate_core_packs_dependencies(
    tx: Transaction,
    pack_ids: List[str],
    marketplace: MarketplaceVersions,
    core_pack_list: List[str],
):
    query = f"""// Returns DEPENDS_ON relationships to content items who are not core packs
    MATCH (pack1)-[r:DEPENDS_ON{{mandatorily:true}}]->(pack2)
    WHERE pack1.object_id in {pack_ids}
    AND NOT r.is_test
    AND NOT pack2.object_id IN {core_pack_list}
    AND "{marketplace}" IN pack1.marketplaces
    AND "{marketplace}" IN pack2.marketplaces
    RETURN pack1, collect(r) as relationships, collect(pack2) as nodes_to
    """
    return {
        item.get("pack1").element_id: Neo4jRelationshipResult(
            node_from=item.get("pack1"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def validate_packs_with_hidden_mandatory_dependencies(
    tx: Transaction,
    pack_ids: List[str],
) -> Dict[str, Neo4jRelationshipResult]:
    """
    Identifies non-hidden packs that have mandatory dependencies on hidden packs.
    Excludes test relationships and deprecated packs.
    Args:
        tx (Transaction): The Neo4j transaction object.
        pack_ids (List[str]): List of pack IDs to check.

    Returns:
        Dict[str, Neo4jRelationshipResult]: Dictionary of packs with hidden dependencies.
    """
    pack_filter = (
        f" AND (pack.object_id in {pack_ids} OR hidden_pack.object_id in {pack_ids})"
        if pack_ids
        else ""
    )
    query = f"""
    // Returns DEPENDS_ON relationships to packs which are hidden
    MATCH (pack:Pack {{hidden:FALSE}})-[r:{RelationshipType.DEPENDS_ON}{{mandatorily:TRUE}}]->(hidden_pack:Pack {{hidden: TRUE}})
    WHERE NOT r.is_test {pack_filter}
    RETURN pack, collect(r) as relationships, collect(hidden_pack) as nodes_to
    """
    return {
        item.get("pack").element_id: Neo4jRelationshipResult(
            node_from=item.get("pack"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def validate_duplicate_ids(
    tx: Transaction, file_paths: List[str]
) -> List[Tuple[graph.Node, List[graph.Node]]]:
    query = f"""// Returns duplicate content items with same id
    MATCH (content_item)
    MATCH (duplicate_content_item)
    WHERE elementId(content_item) <> elementId(duplicate_content_item)
    AND content_item.object_id = duplicate_content_item.object_id
    AND content_item.content_type = duplicate_content_item.content_type
    AND {is_target_available('content_item', 'duplicate_content_item')}
    {f'AND content_item.path in {file_paths}' if file_paths else ''}
    RETURN content_item, collect(duplicate_content_item) AS duplicate_content_items
    """
    return [
        (item.get("content_item"), item.get("duplicate_content_items"))
        for item in run_query(tx, query)
    ]


def get_rule_duplicates_with_packs(
    tx: Transaction,
    content_types: List[str],
    file_paths: List[str],
    pack_paths: List[str],
    validate_all: bool,
) -> List[
    Tuple[graph.Node, graph.Node, List[Dict[str, graph.Node]], Optional[graph.Node]]
]:
    """Returns rules of the given content types that share an id with another active rule, or carry a manual
    original_pack_id, together with their non-variant packs.

    Args:
        tx: The Transaction to contact the graph with.
        content_types: The rule content types to check (e.g. ModelingRule, ParsingRule).
        file_paths: Repo-relative paths of the rule files to check (list-files mode).
        pack_paths: Pack directory prefixes ("Packs/X/"); every rule under them is checked (list-files mode).
        validate_all: When True, every rule of the given content types is checked and the paths are ignored.
    Return:
        One tuple per item: (item, item_pack, duplicates, manual_pack), where duplicates is a list of
        {"node": duplicate item, "pack": its non-variant pack} and manual_pack is the pack that the item's
        original_pack_id points to (None when unset or not found).
    """
    query = f"""// Returns rules that share a content type and an id with another active rule, or that carry a manual
// original_pack_id, each with its non-variant pack. Managed variants share their origin's node, so their packs are skipped.
MATCH (item:{ContentType.BASE_NODE})-[:{RelationshipType.IN_PACK}]->(item_pack:{ContentType.PACK})
WHERE item.content_type IN $content_types
  AND NOT coalesce(item_pack.is_managed_variant, false)
  AND ($validate_all
       OR item.path IN $file_paths
       OR any(pack_path IN $pack_paths WHERE item.path STARTS WITH pack_path))
OPTIONAL MATCH (duplicate:{ContentType.BASE_NODE} {{object_id: item.object_id, content_type: item.content_type}})
      -[:{RelationshipType.IN_PACK}]->(duplicate_pack:{ContentType.PACK})
WHERE elementId(duplicate) <> elementId(item)
  AND NOT coalesce(duplicate_pack.is_managed_variant, false)
  AND {is_target_available("item", "duplicate")}
OPTIONAL MATCH (manual_pack:{ContentType.PACK} {{object_id: item.original_pack_id}})
WITH item, item_pack, manual_pack,
     collect(CASE WHEN duplicate IS NULL THEN NULL ELSE {{node: duplicate, pack: duplicate_pack}} END) AS duplicates
WHERE size(duplicates) > 0 OR item.original_pack_id IS NOT NULL
RETURN item, item_pack, duplicates, manual_pack"""
    return [
        (row["item"], row["item_pack"], row["duplicates"], row["manual_pack"])
        for row in run_query(
            tx,
            query,
            content_types=content_types,
            file_paths=file_paths,
            pack_paths=pack_paths,
            validate_all=validate_all,
        )
    ]


def validate_test_playbook_in_use(
    tx: Transaction, test_playbook_ids: List[str], test_playbooks_ids_to_skip
) -> List[graph.Node]:
    query = """
MATCH (tp:TestPlaybook) WHERE
"""
    if test_playbook_ids:
        query += f" tp.object_id IN {test_playbook_ids} AND"
    query += f"""
 NOT EXISTS {{ MATCH ()-[:TESTED_BY]->(tp) }}
AND tp.deprecated = false
AND NOT (tp.object_id IN {test_playbooks_ids_to_skip})
MATCH (tp)-[:IN_PACK]->(p:Pack)
WHERE p.support = "xsoar"
AND p.deprecated = false
RETURN collect(tp) AS content_items
"""
    # when there a test playbooks that not in use, the query return a list with one item
    return first(
        filter(None, (item.get("content_items") for item in run_query(tx, query))),
        default=[],
    )


def validate_playbook_tests_in_repository(
    tx: Transaction, playbook_paths: List[str]
) -> Dict[str, Neo4jRelationshipResult]:
    query = f"""
    MATCH (content_item_from: Playbook)-[r:{RelationshipType.TESTED_BY}]->(n{{not_in_repository: true}})
    {f'WHERE content_item_from.path in {playbook_paths}' if playbook_paths else ''}
    RETURN content_item_from, collect(r) as relationships, collect(n) as nodes_to
    """
    return {
        item.get("content_item_from").element_id: Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def get_supported_modules_mismatch_dependencies(
    tx: Transaction,
    content_item_ids: List[str],
    mandatory: bool = True,
):
    """Check if any module in contentItemA's supportedModules is NOT in contentItemB's supportedModules.

    Args:
        tx (Transaction): The Neo4j transaction object.
        content_item_ids (List[str]): List of content item IDs to check. If empty, all items are checked.
        mandatory (bool): If True, checks mandatory (mandatorily:true) USES relationships.
                          If False, checks non-mandatory (mandatorily:false) USES relationships.
                          Defaults to True.

    Returns:
        Dict[str, Neo4jRelationshipResult]: Dictionary mapping content item IDs to relationship results.
    """
    mandatorily_value = "true" if mandatory else "false"
    query = f""" // Check if any module in contentItemA's supportedModules is NOT in contentItemB's supportedModules.
    MATCH (contentItemA{{deprecated: false, is_test: false}})-[r:{RelationshipType.USES}{{mandatorily:{mandatorily_value}}}]->(contentItemB)
    WHERE ({content_item_ids} IS NULL OR size({content_item_ids}) = 0 OR contentItemA.object_id IN {content_item_ids})
      AND contentItemB.supportedModules IS NOT NULL AND 'platform' IN contentItemA.marketplaces
      AND NOT ALL(module IN coalesce(contentItemA.supportedModules, {[sm.value for sm in PlatformSupportedModules]}) WHERE module IN contentItemB.supportedModules)
    RETURN contentItemA, collect(r) AS relationships, collect(contentItemB) AS nodes_to
    """
    return {
        item.get("contentItemA").element_id: Neo4jRelationshipResult(
            node_from=item.get("contentItemA"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        for item in run_query(tx, query)
    }


def get_supported_modules_mismatch_commands(
    tx: Transaction,
    content_item_ids: List[str],
):
    """
    Identifies content items that have commands with supportedModules not included in the parent item.

    This function finds content items (like integrations) that have commands with supportedModules
    that are not included in the supportedModules of the parent content item.

    Args:
        tx (Transaction): The Neo4j transaction object.
        content_item_ids (List[str]): List of content item IDs to check. If empty, all items are checked.

    Returns:
        Dict[str, Neo4jRelationshipResult]: Dictionary mapping content item IDs to relationship results.
    """
    query = f""" // Check if any module in command's supportedModules is NOT in parent item's supportedModules
    MATCH (content_item{{deprecated: false}})-[r:{RelationshipType.HAS_COMMAND}]->(command:{ContentType.COMMAND})
    WHERE ({content_item_ids} IS NULL OR size({content_item_ids}) = 0 OR content_item.object_id IN {content_item_ids})
        AND 'platform' IN content_item.marketplaces
        // An incompatibility is only possible if the content item has a specific module list.
        // If its list is empty/null, it supports everything and can't be incompatible.
        AND (content_item.supportedModules IS NOT NULL AND size(content_item.supportedModules) > 0)
        AND
        (
            // CASE 1: The command supports all modules, creating a mismatch with the content item that uses it.
            (r.supportedModules IS NULL OR size(r.supportedModules) = 0)
            OR
            // CASE 2: The command has a specific list, and we find at least one of its
            // supported modules is NOT in the content item's supported module list.
            (any(module IN r.supportedModules WHERE NOT module IN content_item.supportedModules))
        )
    RETURN content_item, collect(r) AS relationships, collect(command) AS nodes_to
    """
    items = run_query(tx, query)
    results = {}
    for item in items:
        node_from = item.get("content_item")
        relationships = item.get("relationships")
        nodes_to = item.get("nodes_to")
        neo_res = Neo4jRelationshipResult(
            node_from,
            relationships,
            nodes_to,
        )
        results[item.get("content_item").element_id] = neo_res
    return results


def get_supported_modules_mismatch_content_items(
    tx: Transaction,
    content_item_ids: List[str],
    mandatory: bool = True,
):
    """
    Fetches all content items that use at least one command with a module support incompatibility.
    This occurs when a content item is supported by a module that the command is not.
    The query assumes an empty or NULL `supportedModules` list on either entity is universal support for all modules.

    Args:
        tx (Transaction): The Neo4j transaction object.
        content_item_ids (List[str]): List of content item IDs to check. If empty, all items are checked.
        mandatory (bool): If True, checks mandatory (mandatorily:true) USES relationships.
                          If False, checks non-mandatory (mandatorily:false) USES relationships.
                          Defaults to True.

    Returns:
        Tuple[Dict[str, Neo4jRelationshipResult], Dict[str, List[str]]]:
            - Dictionary mapping content item element IDs to relationship results.
            - Dictionary mapping content item element IDs to the list of object IDs of
              the commands that genuinely have a module mismatch.
    """
    mandatorily_value = str(mandatory).lower()
    query = f"""
    MATCH (content_item{{deprecated: false, is_test: false}})-[u:{RelationshipType.USES}{{mandatorily:{mandatorily_value}}}]->(c:{ContentType.COMMAND})<-[r:{RelationshipType.HAS_COMMAND}]-()
    WHERE ({content_item_ids} IS NULL OR size({content_item_ids}) = 0 OR content_item.object_id IN {content_item_ids})
        AND 'platform' IN content_item.marketplaces
        // An incompatibility is only possible if the command has a specific module list.
        // If its list is empty/null, it supports everything and can't be incompatible.
        AND (r.supportedModules IS NOT NULL AND size(r.supportedModules) > 0)
        AND
        (
            // CASE 1: The ContentItem supports all modules, creating a mismatch with the specific command.
            (content_item.supportedModules IS NULL OR size(content_item.supportedModules) = 0)
            OR
            // CASE 2: The ContentItem has a specific list, and we find at least one of its
            // supported modules is NOT in the command's supported module list.
            (any(module IN content_item.supportedModules WHERE NOT module IN r.supportedModules))
        )
    RETURN content_item, collect(u) AS relationships, collect(c) AS nodes_to,
        collect(DISTINCT c.object_id) AS mismatched_command_ids"""

    items = run_query(tx, query)
    results = {}
    mismatched_commands_by_item: Dict[str, List[str]] = {}
    for item in items:
        node_from = item.get("content_item")
        relationships = item.get("relationships")
        nodes_to = item.get("nodes_to")
        neo_res = Neo4jRelationshipResult(
            node_from,
            relationships,
            nodes_to,
        )
        element_id = item.get("content_item").element_id
        results[element_id] = neo_res
        mismatched_commands_by_item[element_id] = item.get("mismatched_command_ids")
    return results, mismatched_commands_by_item


def get_agentix_actions_using_content_items(
    tx: Transaction, content_item_ids: List[str]
) -> List[graph.Node]:
    """
    Query graph to return all AgentixActions that use the specified
    Integration, Script, or Playbook IDs.

    This function finds AgentixActions that depend on the given Integrations,
    Scripts, or Playbooks, either directly (for Scripts/Playbooks) or through commands
    (for Integrations).

    When an Integration/Script/Playbook is modified, we need to validate ALL
    AgentixActions that depend on it, regardless of pack, since a breaking
    change affects all dependents.

    Args:
        tx: The Transaction to contact the graph with.
        content_item_ids: List of Integration, Script, or Playbook object IDs to find
            dependent AgentixActions for. If empty, returns ALL AgentixActions.

    Returns:
        List of AgentixAction nodes that use the specified content items.
    """

    # Build filter clause - only filter by IDs if list is provided
    id_filter = (
        f"content_item.object_id IN {content_item_ids} AND " if content_item_ids else ""
    )

    query = f"""
    // Find AgentixActions using commands from specified Integrations
    MATCH (agentix_action:{ContentType.AGENTIX_ACTION})-[:{RelationshipType.USES}]->(c:{ContentType.COMMAND})<-[:{RelationshipType.HAS_COMMAND}]-(content_item:{ContentType.INTEGRATION})
    WHERE {id_filter}{is_target_available("agentix_action", "content_item")}
    RETURN agentix_action

    UNION

    // Find AgentixActions using Scripts directly
    MATCH (agentix_action:{ContentType.AGENTIX_ACTION})-[:{RelationshipType.USES}]->(content_item:{ContentType.SCRIPT})
    WHERE {id_filter}{is_target_available("agentix_action", "content_item")}
    RETURN agentix_action

    UNION

    // Find AgentixActions using Playbooks directly
    MATCH (agentix_action:{ContentType.AGENTIX_ACTION})-[:{RelationshipType.USES}]->(content_item:{ContentType.PLAYBOOK})
    WHERE {id_filter}{is_target_available("agentix_action", "content_item")}
    RETURN agentix_action
    """
    items = run_query(tx, query)
    return [item.get("agentix_action") for item in items]


def validate_managed_playbook_dependencies(
    tx: Transaction,
    file_paths: List[str],
    core_pack_ids: List[str],
) -> Tuple[Dict[str, Neo4jRelationshipResult], Dict[str, str]]:
    """Query graph to find playbooks in managed packs that use scripts or sub-playbooks
    from packs that are neither core packs nor managed packs with the same source.

    Args:
        tx: The Transaction to contact the graph with.
        file_paths: The file paths to filter playbooks. If empty, checks all playbooks.
        core_pack_ids: List of core pack IDs.

    Returns:
        A tuple of:
        - Dict mapping element IDs to Neo4jRelationshipResult for playbooks with invalid dependencies.
        - Dict mapping element IDs to the pack source value.
    """
    query = f"""// Returns managed playbooks using scripts/sub-playbooks from packs with a different source
MATCH (playbook:{ContentType.PLAYBOOK})-[:{RelationshipType.IN_PACK}]->(pack:{ContentType.PACK})
WHERE pack.managed = true
{f'AND playbook.path IN {file_paths}' if file_paths else ''}

// Find dependencies via USES, excluding Commands
MATCH (playbook)-[r:{RelationshipType.USES}]->(dep)
WHERE NOT dep.content_type = "{ContentType.COMMAND}"

// Check the dependency's pack is neither core nor same-source managed
MATCH (dep)-[:{RelationshipType.IN_PACK}]->(dep_pack:{ContentType.PACK})
WHERE NOT dep_pack.object_id IN {core_pack_ids}
AND NOT (coalesce(dep_pack.managed, false) = true AND coalesce(dep_pack.source, "") = pack.source)

RETURN playbook AS content_item_from, pack.source AS source, collect(r) AS relationships, collect(dep) AS nodes_to
"""
    results: Dict[str, Neo4jRelationshipResult] = {}
    sources: Dict[str, str] = {}
    for item in run_query(tx, query):
        element_id = item.get("content_item_from").element_id
        results[element_id] = Neo4jRelationshipResult(
            node_from=item.get("content_item_from"),
            relationships=item.get("relationships"),
            nodes_to=item.get("nodes_to"),
        )
        sources[element_id] = item.get("source", "")
    return results, sources


def get_agent_budget_dependencies(
    tx: Transaction, changed_ids: List[str]
) -> List[dict]:
    """Return, for GR116, each affected AgentixAgent with its dependency nodes.

    Step 1: select affected agents - an empty ``changed_ids`` means every agent
    (validate-all-files), otherwise only those in ``changed_ids`` or using a
    changed action/skill.
    Step 2: return each agent's full node plus its action/skill/collection
    dependency nodes, so GR116 reconstructs and scores them in one query.

    Args:
        tx: The Transaction to contact the graph with.
        changed_ids: object_ids of the modified content items. An empty list
            selects every agent (validate-all-files mode).

    Returns:
        Raw rows ``[{"agent": <node>, "deps": [<node>, ...]}, ...]``. Nodes are
        returned as-is (not reconstructed) because GR116 needs each dependency's
        ``path`` (to re-parse action args/outputs), ``fromversion`` (to dedupe to
        the newest), and ``content_type``, and re-parses the agent node itself.
    """
    # Only agents from this platform version onward are budget-checked (GR116);
    # earlier agents predate the char-budget contract.
    _MIN_AGENT_FROMVERSION = "8.15.0"
    query = f"""
MATCH (a:{ContentType.AGENTIX_AGENT})
WHERE {versioned("a.fromversion")} >= {versioned(_MIN_AGENT_FROMVERSION)}
OPTIONAL MATCH (a)-[:{RelationshipType.USES}]->(changed)
WITH a,
    size($changed_ids) = 0
    OR (a.object_id IN $changed_ids)
    OR (changed IS NOT NULL AND changed.object_id IN $changed_ids) AS is_affected
WITH a WHERE is_affected
WITH DISTINCT a
OPTIONAL MATCH (a)-[:{RelationshipType.USES}]->(dep)
WHERE dep.content_type IN [
    '{ContentType.AGENTIX_ACTION}', '{ContentType.AGENTIX_SKILL}',
    '{ContentType.KNOWLEDGE}'
]
RETURN a AS agent, collect(DISTINCT dep) AS deps
"""
    return [
        {"agent": item.get("agent"), "deps": item.get("deps") or []}
        for item in run_query(tx, query, changed_ids=changed_ids)
    ]
