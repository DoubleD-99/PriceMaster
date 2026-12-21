# Структура базы данных PriceMaster (ER Diagram)

```mermaid
%%{init: {'theme':'dark', 'themeVariables': {'primaryColor':'#E6E6FA', 'primaryBorderColor':'#C9B8E8', 'primaryTextColor':'#333', 'lineColor':'#CCC', 'textColor':'#FFF'}}}%%
erDiagram
    STORES ||--o{ USERS : "store_id (nullable, restrict)"
    STORES ||--o{ STORE_PRODUCTS : "store_id (restrict)"
    PRODUCTS ||--o{ STORE_PRODUCTS : "product_id (restrict)"
    PRODUCTS ||--o{ BARCODES : "product_id (restrict)"
    PRODUCTS ||--o{ INVENTORY : "product_id (restrict)"
    STORES ||--o{ INVENTORY : "store_id (restrict)"
    PRODUCTS ||--o{ SALES_HISTORY : "product_id (restrict)"
    STORES ||--o{ SALES_HISTORY : "store_id (restrict)"
    PRODUCTS ||--o{ PRICE_HISTORY : "product_id (restrict)"
    STORES ||--o{ PRICE_HISTORY : "store_id (restrict)"
    PRICE_RECOMMENDATIONS ||--o{ PRICE_HISTORY : "recommendation_id (nullable)"
    STORES ||--o{ EXTERNAL_FACTORS : "store_id (restrict)"
    PRODUCTS ||--o{ PRICE_RECOMMENDATIONS : "product_id (restrict)"
    STORES ||--o{ PRICE_RECOMMENDATIONS : "store_id (restrict)"

    USERS {
        int id PK
        string username UK "index"
        string password_hash
        string role "storekeeper|store_admin|network_admin"
        int store_id FK "nullable, index"
        bool is_active
        int token_version
    }

    STORES {
        int id PK
        string name
        string address
        string city
    }

    PRODUCTS {
        int id PK
        string name
        string category
        decimal base_cost "Numeric(10,2)"
        int shelf_life_days
        int min_stock "default 0"
        int pack_size ">= 1, default 1"
    }

    STORE_PRODUCTS {
        int id PK
        int product_id FK
        int store_id FK
        decimal current_price "Numeric(10,2)"
        bool is_active
    }

    BARCODES {
        int id PK
        int product_id FK
        string code UK "index"
    }

    INVENTORY {
        int id PK
        int product_id FK "index"
        int store_id FK "index"
        int quantity ">= 0"
        date batch_date "index"
        date expiry_date
    }

    SALES_HISTORY {
        int id PK
        int product_id FK "index"
        int store_id FK "index"
        int quantity_sold
        decimal sale_price "Numeric(10,2)"
        datetime sale_date "timestamptz, index"
    }

    PRICE_HISTORY {
        int id PK
        int product_id FK "index"
        int store_id FK "index"
        decimal old_price "Numeric(10,2)"
        decimal new_price "Numeric(10,2)"
        datetime changed_at "timestamptz, default now()"
        int recommendation_id FK "nullable"
    }

    EXTERNAL_FACTORS {
        int id PK
        int store_id FK "index"
        date date "index"
        string weather_condition
        bool is_holiday
        decimal demand_multiplier "Numeric(5,2), default 1.0"
    }

    PRICE_RECOMMENDATIONS {
        int id PK
        int product_id FK
        int store_id FK "index"
        string action_type
        decimal recommended_value "Numeric(10,2)"
        text reasoning
        string status "default pending"
        decimal expected_impact "Numeric(10,2), default 0"
        datetime created_at "timestamptz, default now()"
    }
```
