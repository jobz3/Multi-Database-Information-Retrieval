import neo4j
import logging

conn = neo4j.GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "password"))

class Neo4jAdapter:
    def __init__(self, uri, user, password):
        self.uri = uri
        self.user = user
        self.password = password
        self.driver = None

    def connect(self):
        try:
            self.driver = neo4j.GraphDatabase.driver(self.uri, auth=(self.user, self.password))
            logging.info("Connected to Neo4j database")
        except Exception as e:
            logging.error(f"Error connecting to Neo4j database: {e}")

    def execute_query(self, query):
        if self.driver is None:
            logging.error("Database connection is not established.")
            return None

        try:
            with self.driver.session() as session:
                result = session.run(query)
                return [record.data() for record in result]
        except Exception as e:
            logging.error(f"Error executing query: {e}")
            return None

    def close(self):
        if self.driver:
            self.driver.close()
            logging.info("Neo4j connection closed")