# main.py - Main graph builder module

import json
import time
from typing import Dict, List, Any, Optional, Set, Tuple
from dataclasses import dataclass
from abc import ABC, abstractmethod

@dataclass
class GraphNode:
    """Represents a node in the financial graph"""
    node_type: str # this is refDataType
    node_id: str
    data: Any  # The actual node data object
    payload: Dict[str, Any]  # JSON representation of the node
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.node_id,
            "type": self.node_type, # refDataType
            "payload": self.payload
        }


@dataclass
class GraphEdge:
    """Represents an edge in the financial graph"""
    source_id: str
    target_id: str
    relationship_type: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source_id,
            "target": self.target_id,
            "relationship": self.relationship_type
        }


class FinancialGraphBuilder:
    """Main class for building financial reference data graphs"""
    
    def __init__(self):
        self.data_access = DataAccessLayer()
        self.config = GraphConfig()
        self.nodes: Dict[str, GraphNode] = {}
        self.edges: List[GraphEdge] = []
        self.visited_nodes: Set[str] = set()
    
    def build_graph(self, node_name: str, id_type: str, id_value: str, 
                   max_depth: int = 3, **kwargs) -> Dict[str, Any]:
        """
        Build a graph starting from the specified root node
        
        Args:
            node_name: Type of the root node (e.g., 'Stock', 'Option')
            id_type: Attribute name to search by (e.g., 'InstrumentId', 'ISIN')
            id_value: Value to search for
            max_depth: Maximum depth to traverse
            **kwargs: Additional optional parameters (source, effective_date, etc.)
        
        Returns:
            Dictionary representing the complete graph
        """
        # Clear previous graph data
        self.nodes.clear()
        self.edges.clear()
        self.visited_nodes.clear()
        
        # Validate inputs
        if not self._validate_node_and_attribute(node_name, id_type):
            raise ValueError(f"Invalid node_name '{node_name}' or id_type '{id_type}'")
        
        # Build the graph starting from root node
        root_node_id = self._build_node_recursive(
            node_name, id_type, id_value, depth=0, max_depth=max_depth, **kwargs
        )
        
        if not root_node_id:
            raise ValueError(f"No {node_name} found with {id_type} = {id_value}")
        
        return self._generate_graph_json()
    
    def _validate_node_and_attribute(self, node_name: str, id_type: str) -> bool:
        """Validate that the node type and attribute are valid"""
        valid_nodes = self.config.get_valid_node_types()
        if node_name not in valid_nodes:
            return False
        
        valid_attributes = self.config.get_node_attributes(node_name)
        return id_type in valid_attributes
    
    def _build_node_recursive(self, node_type: str, id_type: str, id_value: str, 
                            depth: int, max_depth: int, **kwargs) -> Optional[str]:
        """Recursively build nodes and relationships"""
        if depth > max_depth:
            return None
        
        # Generate unique node identifier
        node_id = f"{node_type}_{id_type}_{id_value}"
        
        # Skip if already processed
        if node_id in self.visited_nodes:
            return node_id
        
        # Fetch node data
        node_data = self.data_access.get_node_by_attribute(node_type, id_type, id_value, **kwargs)
        if not node_data:
            return None
        
        # Create and store the node
        node_obj = node_data  # This is now the actual node object from data fetcher
        node_payload = self.data_access.get_node_payload(node_type, node_obj)
        
        graph_node = GraphNode(
            node_type=node_type,
            node_id=node_id,
            data=node_obj,
            payload=node_payload
        )
        self.nodes[node_id] = graph_node
        self.visited_nodes.add(node_id)
        
        # Build relationships
        self._build_relationships(graph_node, depth, max_depth, **kwargs)
        
        return node_id
    
    def _build_relationships(self, source_node: GraphNode, depth: int, max_depth: int, **kwargs):
        """Build relationships from the current node with lazy loading support"""
        # Get all relationships for this node type
        all_relationships = self.config.get_node_relationships(source_node.node_type)
        
        # Separate eager and lazy relationships
        eager_relationships = []
        lazy_relationships = []
        
        for relationship in all_relationships:
            load_type = relationship.get("load_type", "eager")
            if load_type == "eager":
                eager_relationships.append(relationship)
            else:
                lazy_relationships.append(relationship)
        
        # Process eager relationships normally
        for relationship in eager_relationships:
            self._process_relationship(source_node, relationship, depth, max_depth, **kwargs)
        
        # Add lazy relationship metadata to the source node's payload
        if lazy_relationships:
            lazy_metadata = self._generate_lazy_relationship_metadata(source_node, lazy_relationships, **kwargs)
            source_node.payload["_lazy_relationships"] = lazy_metadata
    
    def _process_relationship(self, source_node: GraphNode, relationship: Dict[str, Any], 
                            depth: int, max_depth: int, **kwargs):
        """Process a single relationship (eager or lazy sample)"""
        # Check if this is a lazy relationship with sample_size
        sample_size = relationship.get("sample_size")
        load_type = relationship.get("load_type", "eager")
        
        # Get related node references
        related_node_refs = self.data_access.get_related_nodes(
            source_node.node_type, 
            source_node.data,
            relationship, 
            **kwargs
        )
        
        # If lazy with sample, limit the results
        if load_type == "lazy_load" and sample_size:
            related_node_refs = related_node_refs[:sample_size]
        
        # Build the related nodes
        for id_type, id_value in related_node_refs:
            target_node_type = relationship['target_type']
            
            # Recursively build the target node
            target_node_id = self._build_node_recursive(
                target_node_type, 
                id_type, 
                id_value, 
                depth + 1, 
                max_depth, 
                **kwargs
            )
            
            if target_node_id:
                # Create edge
                edge = GraphEdge(
                    source_id=source_node.node_id,
                    target_id=target_node_id,
                    relationship_type=relationship['relationship_type']
                )
                self.edges.append(edge)
    
    def _generate_lazy_relationship_metadata(self, source_node: GraphNode, 
                                           lazy_relationships: List[Dict[str, Any]], 
                                           **kwargs) -> List[Dict[str, Any]]:
        """Generate metadata for lazy relationships"""
        lazy_metadata = []
        
        for relationship in lazy_relationships:
            # Get count of related nodes
            related_count = self.data_access.get_related_nodes_count(
                source_node.node_type,
                source_node.data,
                relationship,
                **kwargs
            )
            
            # Build metadata for this lazy relationship
            relationship_metadata = {
                "relationship_type": relationship["relationship_type"],
                "target_type": relationship["target_type"],
                "load_type": "lazy_load",
                "total_count": related_count,
                "priority": relationship.get("priority", "medium"),
                "loaded_sample_size": relationship.get("sample_size", 0),
                "pagination": relationship.get("pagination", {}),
                "ui_hints": {
                    "display_as": "expandable_node",
                    "icon": self._get_relationship_icon(relationship["relationship_type"]),
                    "label": self._get_relationship_label(relationship["relationship_type"], related_count),
                    "action": "open_in_new_tab" if related_count > 100 else "expand_inline"
                }
            }
            
            lazy_metadata.append(relationship_metadata)
        
        return lazy_metadata
    
    def _get_relationship_icon(self, relationship_type: str) -> str:
        """Get UI icon for relationship type"""
        icon_mapping = {
            "IS_UNDERLIER": "options",
            "HAS_COMPONENT": "components", 
            "HAS_HISTORICAL_PRICES": "chart",
            "HAS_NEWS": "news",
            "HAS_ANALYST_COVERAGE": "analyst"
        }
        return icon_mapping.get(relationship_type, "link")
    
    def _get_relationship_label(self, relationship_type: str, count: int) -> str:
        """Get UI label for relationship"""
        label_mapping = {
            "IS_UNDERLIER": f"Options ({count})",
            "HAS_COMPONENT": f"Components ({count})",
            "HAS_HISTORICAL_PRICES": f"Price History ({count})",
            "HAS_NEWS": f"News ({count})",
            "HAS_ANALYST_COVERAGE": f"Analyst Coverage ({count})"
        }
        return label_mapping.get(relationship_type, f"Related ({count})")
    
    def build_lazy_relationship(self, node_type: str, node_id: str, relationship_type: str, 
                               target_type: str, page: int = 1, page_size: int = 50, 
                               filters: Dict[str, Any] = None, **kwargs) -> Dict[str, Any]:
        """Build a lazy relationship separately (for UI expansion/new tab)"""
        # Find the source node
        source_node_obj = self.data_access.get_node_by_attribute(node_type, "id", node_id, **kwargs)
        if not source_node_obj:
            raise ValueError(f"Source node {node_type}:{node_id} not found")
        
        # Get relationship configuration
        relationship_config = self.config.get_relationship_config(node_type, relationship_type, target_type)
        if not relationship_config:
            raise ValueError(f"Relationship {relationship_type} not found")
        
        # Get paginated related nodes
        related_refs = self.data_access.get_related_nodes_paginated(
            node_type, source_node_obj, relationship_config,
            page=page, page_size=page_size, filters=filters or {}, **kwargs
        )
        
        # Build the nodes and edges
        lazy_nodes = []
        lazy_edges = []
        
        for id_type, id_value in related_refs:
            target_node_obj = self.data_access.get_node_by_attribute(target_type, id_type, id_value, **kwargs)
            if target_node_obj:
                target_payload = self.data_access.get_node_payload(target_type, target_node_obj)
                target_node_id = f"{target_type}_{id_type}_{id_value}"
                
                lazy_nodes.append({
                    "id": target_node_id,
                    "type": target_type,
                    "payload": target_payload
                })
                
                lazy_edges.append({
                    "source": node_id,
                    "target": target_node_id,
                    "relationship": relationship_type
                })
        
        # Get total count for pagination
        total_count = self.data_access.get_related_nodes_count(node_type, source_node_obj, relationship_config, **kwargs)
        
        return {
            "nodes": lazy_nodes,
            "edges": lazy_edges,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total_count": total_count,
                "total_pages": (total_count + page_size - 1) // page_size,
                "has_next": page * page_size < total_count,
                "has_previous": page > 1
            },
            "metadata": {
                "relationship_type": relationship_type,
                "source_node": node_id,
                "target_type": target_type,
                "applied_filters": filters or {}
            }
        }
    
    def _generate_graph_json(self) -> Dict[str, Any]:
        """Generate the final graph JSON representation"""
        return {
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [edge.to_dict() for edge in self.edges],
            "metadata": {
                "total_nodes": len(self.nodes),
                "total_edges": len(self.edges),
                "node_types": list(set(node.node_type for node in self.nodes.values()))
            }
        }


def main():
    """Example usage of the financial graph builder"""
    builder = FinancialGraphBuilder()
    
    try:
        # Example 1: Build graph for a Stock
        print("Building graph for Stock with InstrumentId A12345...")
        graph = builder.build_graph(
            node_name="Stock",
            id_type="InstrumentId", 
            id_value="A12345",
            max_depth=2,
            source="Bloomberg",
            effective_date="2024-01-01"
        )
        
        print("Graph JSON:")
        print(json.dumps(graph, indent=2))
        
        print("\n" + "="*50 + "\n")
        
        # Example 2: Build graph for an Option
        print("Building graph for Option with InstrumentId O67890...")
        graph2 = builder.build_graph(
            node_name="Option",
            id_type="InstrumentId",
            id_value="O67890",
            max_depth=2
        )
        
        print("Graph JSON:")
        print(json.dumps(graph2, indent=2))
        
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    main()


# graph_config.py - Configuration for graph structure and relationships

from typing import Dict, List, Any


class GraphConfig:
    """Configuration class that defines node types, attributes, and relationships"""
    
    def __init__(self):
        self._node_attributes = {
            "Stock": ["InstrumentId", "ISIN"],
            "Option": ["InstrumentId", "ISIN", "OCC_Symbol"],
            "Listing": ["TradingLineId", "RIC", "BloombergTicker"],
            "Exchange": ["ExchangeId"],
            "Instrumentparty": ["iPartyId"],
            "Entity": ["ECI", "LEI", "entityId"]
        }
        
        self._primary_identifiers = {
            "Stock": "InstrumentId",
            "Option": "InstrumentId", 
            "Listing": "TradingLineId",
            "Exchange": "ExchangeId",
            "Instrumentparty": "iPartyId",
            "Entity": "entityId"
        }
        
        self._relationships = {
            "Stock": [
                {"relationship_type": "HAS", "target_type": "Listing"},
                {"relationship_type": "HAS_ISSUER", "target_type": "Instrumentparty"},
                {"relationship_type": "IS_UNDERLIER", "target_type": "Option"}
            ],
            "Option": [
                {"relationship_type": "HAS", "target_type": "Listing"},
                {"relationship_type": "HAS_UNDERLIER", "target_type": "Stock"}
            ],
            "Listing": [
                {"relationship_type": "HAS", "target_type": "Exchange"}
            ],
            "Instrumentparty": [
                {"relationship_type": "HAS", "target_type": "Entity"}
            ]
        }
    
    def get_valid_node_types(self) -> List[str]:
        """Get list of all valid node types"""
        return list(self._node_attributes.keys())
    
    def get_node_attributes(self, node_type: str) -> List[str]:
        """Get valid attributes for a node type"""
        return self._node_attributes.get(node_type.lower(), [])
    
    def get_primary_identifier(self, node_type: str) -> str:
        """Get the primary identifier attribute for a node type"""
        return self._primary_identifiers.get(node_type.lower(), "id")
    
    def get_node_relationships(self, node_type: str) -> List[Dict[str, str]]:
        """Get relationships for a node type"""
        return self._relationships.get(node_type.lower(), [])
    
    def add_node_type(self, node_type: str, attributes: List[str], 
                     primary_identifier: str, relationships: List[Dict[str, str]] = None):
        """Add a new node type to the configuration"""
        node_type = node_type.lower()
        self._node_attributes[node_type] = attributes
        self._primary_identifiers[node_type] = primary_identifier
        if relationships:
            self._relationships[node_type] = relationships
    
    def add_relationship(self, source_type: str, relationship_type: str, target_type: str):
        """Add a new relationship between node types"""
        source_type = source_type.lower()
        if source_type not in self._relationships:
            self._relationships[source_type] = []
        
        self._relationships[source_type].append({
            "relationship_type": relationship_type,
            "target_type": target_type.lower()
        })


# data_access.py - Mock data access layer (replace with real database calls)

from typing import Dict, List, Any, Optional


# data_access.py - Enhanced data access layer with function-based architecture

from typing import Dict, List, Any, Optional, Callable, Tuple
from dataclasses import dataclass
from unittest.mock import Mock
import logging


# Mock database objects to simulate real database entities
@dataclass
class StockEntity:
    """Mock database Entity for Stock"""
    instrument_id: str
    isin: str
    name: str
    sector: str
    currency: str
    market_cap: Optional[int] = None
    
    def get_id(self) -> str:
        return self.instrument_id


@dataclass  
class OptionEntity:
    """Mock database Entity for Option"""
    instrument_id: str
    isin: str
    occ_symbol: str
    strike: float
    expiry: str
    option_type: str
    underlier_id: str
    
    def get_id(self) -> str:
        return self.instrument_id


@dataclass
class ListingEntity:
    """Mock database Entity for Listing"""
    trading_line_id: str
    ric: str
    bloomberg_ticker: str
    instrument_id: str
    exchange_id: str
    
    def get_id(self) -> str:
        return self.trading_line_id


@dataclass
class ExchangeEntity:
    """Mock database Entity for Exchange"""
    exchange_id: str
    name: str
    country: str
    timezone: str
    
    def get_id(self) -> str:
        return self.exchange_id


@dataclass
class InstrumentPartyEntity:
    """Mock database Entity for InstrumentParty"""
    iparty_id: str
    role: str
    instrument_id: str
    entity_id: str
    
    def get_id(self) -> str:
        return self.iparty_id


@dataclass
class EntityEntity:
    """Mock database Entity for Entity"""
    entity_id: str
    eci: str
    lei: str
    legal_name: str
    country: str
    
    def get_id(self) -> str:
        return self.entity_id


class DataAccessLayer:
    """Enhanced data access layer with function-based architecture"""
    
    def __init__(self):
        # Initialize mock database
        self._init_mock_database()
        
        # Initialize function mappings
        self._init_data_fetchers()
        self._init_payload_generators()
        self._init_relationship_resolvers()
        
        self.logger = logging.getLogger(__name__)
    
    def _init_mock_database(self):
        """Initialize mock database entities"""
        # Mock stocks
        self.mock_stocks = [
            StockEntity("A12345", "US0378331005", "Apple Inc.", "Technology", "USD", 3000000000000),
            StockEntity("S99999", "US9311421039", "Walmart Inc.", "Consumer Staples", "USD", 400000000000)
        ]
        
        # Mock options
        self.mock_options = [
            OptionEntity("O67890", "US0378331005O", "AAPL240315C00150000", 150.0, "2024-03-15", "Call", "A12345")
        ]
        
        # Mock listings
        self.mock_listings = [
            ListingEntity("L11111", "AAPL.O", "AAPL US", "A12345", "EX001"),
            ListingEntity("L22222", "WMT.N", "WMT US", "S99999", "EX002"),
            ListingEntity("L33333", "AAPL240315C150.O", "AAPL US 03/15/24 C150", "O67890", "EX001")
        ]
        
        # Mock exchanges
        self.mock_exchanges = [
            ExchangeEntity("EX001", "NASDAQ", "US", "America/New_York"),
            ExchangeEntity("EX002", "NYSE", "US", "America/New_York")
        ]
        
        # Mock instrument parties
        self.mock_instrument_parties = [
            InstrumentPartyEntity("IP001", "Issuer", "A12345", "E001"),
            InstrumentPartyEntity("IP002", "Issuer", "S99999", "E002")
        ]
        
        # Mock entities
        self.mock_entities = [
            EntityEntity("E001", "US-AAPL", "HWUPKR0MPOU8FGXBT394", "Apple Inc.", "US"),
            EntityEntity("E002", "US-WMT", "TL2DG5YKK4W7WPQQ6Z90", "Walmart Inc.", "US")
        ]
    
    def _init_data_fetchers(self):
        """Initialize data fetcher functions for each node type"""
        self.data_fetchers: Dict[str, Callable] = {
            "Stock": self._fetch_stock_data,
            "Option": self._fetch_option_data,
            "Listing": self._fetch_listing_data,
            "Exchange": self._fetch_exchange_data,
            "Instrumentparty": self._fetch_instrumentparty_data,
            "Entity": self._fetch_entity_data
        }
    
    def _init_payload_generators(self):
        """Initialize payload generator functions for each node type"""
        self.payload_generators: Dict[str, Callable] = {
            "Stock": self._generate_stock_payload,
            "Option": self._generate_option_payload,
            "Listing": self._generate_listing_payload,
            "Exchange": self._generate_exchange_payload,
            "Instrumentparty": self._generate_instrumentparty_payload,
            "Entity": self._generate_entity_payload
        }
    
    def _init_relationship_resolvers(self):
        """Initialize relationship resolver functions"""
        self.relationship_resolvers: Dict[Tuple[str, str, str], Callable] = {
            ("Stock", "HAS", "Listing"): self._resolve_stock_has_listing,
            ("Stock", "HAS_ISSUER", "Instrumentparty"): self._resolve_stock_has_issuer,
            ("Stock", "IS_UNDERLIER", "Option"): self._resolve_stock_is_underlier,
            ("Option", "HAS", "Listing"): self._resolve_option_has_listing,
            ("Option", "HAS_UNDERLIER", "Stock"): self._resolve_option_has_underlier,
            ("Listing", "HAS", "Exchange"): self._resolve_listing_has_exchange,
            ("Instrumentparty", "HAS", "Entity"): self._resolve_instrumentparty_has_entity
        }
    
    # Data Fetcher Functions
    def _fetch_stock_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[StockEntity]:
        """Fetch Stock data from mock database"""
        self.logger.debug(f"Fetching Stock data: {attribute}={value}")
        
        for Stock in self.mock_stocks:
            if attribute == "InstrumentId" and Stock.instrument_id == value:
                return Stock
            elif attribute == "ISIN" and Stock.isin == value:
                return Stock
        return None
    
    def _fetch_option_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[OptionEntity]:
        """Fetch Option data from mock database"""
        self.logger.debug(f"Fetching Option data: {attribute}={value}")
        
        for Option in self.mock_options:
            if attribute == "InstrumentId" and Option.instrument_id == value:
                return Option
            elif attribute == "ISIN" and Option.isin == value:
                return Option
            elif attribute == "OCC_Symbol" and Option.occ_symbol == value:
                return Option
        return None
    
    def _fetch_listing_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[ListingEntity]:
        """Fetch Listing data from mock database"""
        self.logger.debug(f"Fetching Listing data: {attribute}={value}")
        
        for Listing in self.mock_listings:
            if attribute == "TradingLineId" and Listing.trading_line_id == value:
                return Listing
            elif attribute == "RIC" and Listing.ric == value:
                return Listing
            elif attribute == "BloombergTicker" and Listing.bloomberg_ticker == value:
                return Listing
        return None
    
    def _fetch_exchange_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[ExchangeEntity]:
        """Fetch Exchange data from mock database"""
        self.logger.debug(f"Fetching Exchange data: {attribute}={value}")
        
        for Exchange in self.mock_exchanges:
            if attribute == "ExchangeId" and Exchange.exchange_id == value:
                return Exchange
        return None
    
    def _fetch_instrumentparty_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[InstrumentPartyEntity]:
        """Fetch instrument party data from mock database"""
        self.logger.debug(f"Fetching instrument party data: {attribute}={value}")
        
        for iparty in self.mock_instrument_parties:
            if attribute == "iPartyId" and iparty.iparty_id == value:
                return iparty
        return None
    
    def _fetch_entity_data(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[EntityEntity]:
        """Fetch Entity data from mock database"""
        self.logger.debug(f"Fetching Entity data: {attribute}={value}")
        
        for Entity in self.mock_entities:
            if attribute == "entityId" and Entity.entity_id == value:
                return Entity
            elif attribute == "ECI" and Entity.eci == value:
                return Entity
            elif attribute == "LEI" and Entity.lei == value:
                return Entity
        return None
    
    # Payload Generator Functions
    def _generate_stock_payload(self, node_obj: StockEntity) -> Dict[str, Any]:
        """Generate JSON payload for Stock node"""
        return {
            "InstrumentId": node_obj.instrument_id,
            "ISIN": node_obj.isin,
            "name": node_obj.name,
            "sector": node_obj.sector,
            "currency": node_obj.currency,
            "marketCap": node_obj.market_cap,
            "nodeType": "Stock"
        }
    
    def _generate_option_payload(self, node_obj: OptionEntity) -> Dict[str, Any]:
        """Generate JSON payload for Option node"""
        return {
            "InstrumentId": node_obj.instrument_id,
            "ISIN": node_obj.isin,
            "OCC_Symbol": node_obj.occ_symbol,
            "strike": node_obj.strike,
            "expiry": node_obj.expiry,
            "optionType": node_obj.option_type,
            "underlierId": node_obj.underlier_id,
            "nodeType": "Option"
        }
    
    def _generate_listing_payload(self, node_obj: ListingEntity) -> Dict[str, Any]:
        """Generate JSON payload for Listing node"""
        return {
            "TradingLineId": node_obj.trading_line_id,
            "RIC": node_obj.ric,
            "BloombergTicker": node_obj.bloomberg_ticker,
            "InstrumentId": node_obj.instrument_id,
            "ExchangeId": node_obj.exchange_id,
            "nodeType": "Listing"
        }
    
    def _generate_exchange_payload(self, node_obj: ExchangeEntity) -> Dict[str, Any]:
        """Generate JSON payload for Exchange node"""
        return {
            "ExchangeId": node_obj.exchange_id,
            "name": node_obj.name,
            "country": node_obj.country,
            "timezone": node_obj.timezone,
            "nodeType": "Exchange"
        }
    
    def _generate_instrumentparty_payload(self, node_obj: InstrumentPartyEntity) -> Dict[str, Any]:
        """Generate JSON payload for instrument party node"""
        return {
            "iPartyId": node_obj.iparty_id,
            "role": node_obj.role,
            "InstrumentId": node_obj.instrument_id,
            "entityId": node_obj.entity_id,
            "nodeType": "Instrumentparty"
        }
    
    def _generate_entity_payload(self, node_obj: EntityEntity) -> Dict[str, Any]:
        """Generate JSON payload for Entity node"""
        return {
            "entityId": node_obj.entity_id,
            "ECI": node_obj.eci,
            "LEI": node_obj.lei,
            "legalName": node_obj.legal_name,
            "country": node_obj.country,
            "nodeType": "Entity"
        }
    
    # Relationship Resolver Functions
    def _resolve_stock_has_listing(self, source_node_type: str, source_node_obj: StockEntity, 
                                  relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Stock HAS Listing relationships"""
        related_refs = []
        for Listing in self.mock_listings:
            if Listing.instrument_id == source_node_obj.instrument_id:
                related_refs.append(("TradingLineId", Listing.trading_line_id))
        return related_refs
    
    def _resolve_stock_has_issuer(self, source_node_type: str, source_node_obj: StockEntity,
                                 relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Stock HAS_ISSUER Instrumentparty relationships"""
        related_refs = []
        for iparty in self.mock_instrument_parties:
            if iparty.instrument_id == source_node_obj.instrument_id and iparty.role == "Issuer":
                related_refs.append(("iPartyId", iparty.iparty_id))
        return related_refs
    
    def _resolve_stock_is_underlier(self, source_node_type: str, source_node_obj: StockEntity,
                                   relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Stock IS_UNDERLIER Option relationships"""
        related_refs = []
        for Option in self.mock_options:
            if Option.underlier_id == source_node_obj.instrument_id:
                related_refs.append(("InstrumentId", Option.instrument_id))
        return related_refs
    
    def _resolve_option_has_listing(self, source_node_type: str, source_node_obj: OptionEntity,
                                   relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Option HAS Listing relationships"""
        related_refs = []
        for Listing in self.mock_listings:
            if Listing.instrument_id == source_node_obj.instrument_id:
                related_refs.append(("TradingLineId", Listing.trading_line_id))
        return related_refs
    
    def _resolve_option_has_underlier(self, source_node_type: str, source_node_obj: OptionEntity,
                                     relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Option HAS_UNDERLIER Stock relationships"""
        related_refs = []
        for Stock in self.mock_stocks:
            if Stock.instrument_id == source_node_obj.underlier_id:
                related_refs.append(("InstrumentId", Stock.instrument_id))
        return related_refs
    
    def _resolve_listing_has_exchange(self, source_node_type: str, source_node_obj: ListingEntity,
                                     relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Listing HAS Exchange relationships"""
        related_refs = []
        for Exchange in self.mock_exchanges:
            if Exchange.exchange_id == source_node_obj.exchange_id:
                related_refs.append(("ExchangeId", Exchange.exchange_id))
        return related_refs
    
    def _resolve_instrumentparty_has_entity(self, source_node_type: str, source_node_obj: InstrumentPartyEntity,
                                           relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Resolve Instrumentparty HAS Entity relationships"""
        related_refs = []
        for Entity in self.mock_entities:
            if Entity.entity_id == source_node_obj.entity_id:
                related_refs.append(("entityId", Entity.entity_id))
        return related_refs
    
    # Public Interface Methods
    def get_node_by_attribute(self, node_type: str, attribute: str, value: str, **kwargs) -> Optional[Any]:
        """Get a node object by its attribute value"""
        node_type_lower = node_type.lower()
        
        if node_type_lower not in self.data_fetchers:
            self.logger.error(f"No data fetcher found for node type: {node_type}")
            return None
        
        fetcher_func = self.data_fetchers[node_type_lower]
        return fetcher_func(node_type, attribute, value, **kwargs)
    
    def get_node_payload(self, node_type: str, node_obj: Any) -> Dict[str, Any]:
        """Generate JSON payload for a node object"""
        node_type_lower = node_type.lower()
        
        if node_type_lower not in self.payload_generators:
            self.logger.error(f"No payload generator found for node type: {node_type}")
            return {"error": f"No payload generator for {node_type}"}
        
        payload_func = self.payload_generators[node_type_lower]
        return payload_func(node_obj)
    
    def get_related_nodes(self, source_node_type: str, source_node_obj: Any, 
                         relationship: Dict[str, str], **kwargs) -> List[Tuple[str, str]]:
        """Get nodes related to the source node via the specified relationship"""
        relationship_key = (
            source_node_type.lower(),
            relationship["relationship_type"], 
            relationship["target_type"].lower()
        )
        
        if relationship_key not in self.relationship_resolvers:
            self.logger.warning(f"No relationship resolver found for: {relationship_key}")
            return []
        
        resolver_func = self.relationship_resolvers[relationship_key]
        return resolver_func(source_node_type, source_node_obj, relationship, **kwargs)
    
    # Extension methods for adding new functionality
    def add_data_fetcher(self, node_type: str, fetcher_func: Callable):
        """Add a new data fetcher function for a node type"""
        self.data_fetchers[node_type.lower()] = fetcher_func
    
    def add_payload_generator(self, node_type: str, generator_func: Callable):
        """Add a new payload generator function for a node type"""
        self.payload_generators[node_type.lower()] = generator_func
    
    def get_related_nodes_count(self, source_node_type: str, source_node_obj: Any, 
                              relationship: Dict[str, str], **kwargs) -> int:
        """Get count of related nodes without loading them (for lazy loading)"""
        relationship_key = (
            source_node_type.lower(),
            relationship["relationship_type"], 
            relationship["target_type"].lower()
        )
        
        if relationship_key not in self.relationship_resolvers:
            self.logger.warning(f"No relationship resolver found for: {relationship_key}")
            return 0
        
        # Get all related references and count them
        resolver_func = self.relationship_resolvers[relationship_key]
        related_refs = resolver_func(source_node_type, source_node_obj, relationship, **kwargs)
        
        return len(related_refs)
    
    def get_related_nodes_paginated(self, source_node_type: str, source_node_obj: Any, 
                                  relationship: Dict[str, str], page: int = 1, 
                                  page_size: int = 50, filters: Dict[str, Any] = None, 
                                  **kwargs) -> List[Tuple[str, str]]:
        """Get paginated related nodes (for lazy loading)"""
        relationship_key = (
            source_node_type.lower(),
            relationship["relationship_type"], 
            relationship["target_type"].lower()
        )
        
        if relationship_key not in self.relationship_resolvers:
            self.logger.warning(f"No relationship resolver found for: {relationship_key}")
            return []
        
        # Get all related references
        resolver_func = self.relationship_resolvers[relationship_key]
        all_related_refs = resolver_func(source_node_type, source_node_obj, relationship, **kwargs)
        
        # Apply filters if provided
        if filters:
            all_related_refs = self._apply_relationship_filters(
                all_related_refs, relationship["target_type"], filters
            )
        
        # Apply pagination
        start_index = (page - 1) * page_size
        end_index = start_index + page_size
        
        return all_related_refs[start_index:end_index]
    
    def _apply_relationship_filters(self, related_refs: List[Tuple[str, str]], 
                                  target_type: str, filters: Dict[str, Any]) -> List[Tuple[str, str]]:
        """Apply filters to related node references"""
        if not filters:
            return related_refs
        
        # This is a simplified implementation - in production, you'd want to 
        # push filters down to the database level for efficiency
        filtered_refs = []
        
        for id_type, id_value in related_refs:
            # Get the actual node to check filters
            target_node = self.get_node_by_attribute(target_type, id_type, id_value)
            if target_node and self._node_matches_filters(target_node, filters):
                filtered_refs.append((id_type, id_value))
        
        return filtered_refs
    
    def _node_matches_filters(self, node_obj: Any, filters: Dict[str, Any]) -> bool:
        """Check if a node matches the given filters"""
        for filter_key, filter_value in filters.items():
            if hasattr(node_obj, filter_key):
                node_value = getattr(node_obj, filter_key)
                
                # Handle different filter types
                if isinstance(filter_value, dict):
                    # Range filter: {"min": 100, "max": 200}
                    if "min" in filter_value and node_value < filter_value["min"]:
                        return False
                    if "max" in filter_value and node_value > filter_value["max"]:
                        return False
                elif isinstance(filter_value, list):
                    # List filter: ["Technology", "Healthcare"]
                    if node_value not in filter_value:
                        return False
                else:
                    # Exact match filter
                    if node_value != filter_value:
                        return False
        
        return True
    
    def add_relationship_mapping(self, source_type: str, relationship_type: str, 
                               target_type: str, mapping_func):
        """Add a relationship mapping function"""
        key = (source_type.lower(), relationship_type, target_type.lower())
        self.relationship_resolvers[key] = mapping_func
