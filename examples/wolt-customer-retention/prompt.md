# Prompt (verbatim)

Project: Wolt Customer Retention Analysis

Data files (ONLY read these data files):
- scratch/data/first_purchases.csv
  Fields: First Purchase Date (UTC), First Purchase Product Line ('Restaurant' or 'Retail store'), User ID, Purchase ID, Venue ID
- scratch/data/purchases.csv
  Fields: Purchases Date (UTC), Product Line ('Restaurant' or 'Retail store'), User ID, Purchase ID, Venue ID

Background & Questions to Answer:
Customer retention measures how engaged and loyal customers are — whether they continue using the service after their first purchase. We want to see how well Wolt manages to retain its customers month after month based on when users made their first ever purchase.

1. Technical assessment:
   Create visualizations showing the monthly customer retention per product line to communicate:
   - Cohort-based monthly retention for the Retail product line
   - Cohort-based monthly retention for the Restaurant product line
   Please solve the retention calculations using SQL (e.g., DuckDB / SQLite / SQL in Python), and save and share your SQL script specifying the SQL dialect used.

2. Thinking about the next steps — answer all of the following:
   - What assumptions about the data did you make when creating your retention charts?
   - Did you encounter any problems in the data?
   - Which additional data sources or business information do you think could be used to improve your solution?

Deliverables:
- Visualizations and answers in English
- Your SQL script (mentioning the SQL dialect used) used to arrive at your results
