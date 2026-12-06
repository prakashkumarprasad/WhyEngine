# Data discovery (Stage 1)

Notebook: `pipeline/notebooks/01_discovery.py` (read-only).

Run it in the Databricks workspace and paste the full output below. Do not edit the output.

## Output
Spark version: 4.2.0
Sample schema: samples.tpcds_sf1
SHOW TABLES IN samples.tpcds_sf1
+---------+----------------------+-----------+
|database |tableName             |isTemporary|
+---------+----------------------+-----------+
|tpcds_sf1|call_center           |false      |
|tpcds_sf1|catalog_page          |false      |
|tpcds_sf1|catalog_returns       |false      |
|tpcds_sf1|catalog_sales         |false      |
|tpcds_sf1|customer              |false      |
|tpcds_sf1|customer_address      |false      |
|tpcds_sf1|customer_demographics |false      |
|tpcds_sf1|date_dim              |false      |
|tpcds_sf1|household_demographics|false      |
|tpcds_sf1|income_band           |false      |
|tpcds_sf1|inventory             |false      |
|tpcds_sf1|item                  |false      |
|tpcds_sf1|promotion             |false      |
|tpcds_sf1|reason                |false      |
|tpcds_sf1|ship_mode             |false      |
|tpcds_sf1|store                 |false      |
|tpcds_sf1|store_returns         |false      |
|tpcds_sf1|store_sales           |false      |
|tpcds_sf1|time_dim              |false      |
|tpcds_sf1|warehouse             |false      |
+---------+----------------------+-----------+
only showing top 20 rows
=== DESCRIBE samples.tpcds_sf1.store_sales ===
+---------------------+------------+-------+
|col_name             |data_type   |comment|
+---------------------+------------+-------+
|ss_sold_date_sk      |int         |NULL   |
|ss_sold_time_sk      |int         |NULL   |
|ss_item_sk           |int         |NULL   |
|ss_customer_sk       |int         |NULL   |
|ss_cdemo_sk          |int         |NULL   |
|ss_hdemo_sk          |int         |NULL   |
|ss_addr_sk           |int         |NULL   |
|ss_store_sk          |int         |NULL   |
|ss_promo_sk          |int         |NULL   |
|ss_ticket_number     |bigint      |NULL   |
|ss_quantity          |int         |NULL   |
|ss_wholesale_cost    |decimal(7,2)|NULL   |
|ss_list_price        |decimal(7,2)|NULL   |
|ss_sales_price       |decimal(7,2)|NULL   |
|ss_ext_discount_amt  |decimal(7,2)|NULL   |
|ss_ext_sales_price   |decimal(7,2)|NULL   |
|ss_ext_wholesale_cost|decimal(7,2)|NULL   |
|ss_ext_list_price    |decimal(7,2)|NULL   |
|ss_ext_tax           |decimal(7,2)|NULL   |
|ss_coupon_amt        |decimal(7,2)|NULL   |
+---------------------+------------+-------+
only showing top 20 rows
--- 5 sample rows from samples.tpcds_sf1.store_sales ---
+---------------+---------------+----------+--------------+-----------+-----------+----------+-----------+-----------+----------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+-----------+-------------------+-------------+
|ss_sold_date_sk|ss_sold_time_sk|ss_item_sk|ss_customer_sk|ss_cdemo_sk|ss_hdemo_sk|ss_addr_sk|ss_store_sk|ss_promo_sk|ss_ticket_number|ss_quantity|ss_wholesale_cost|ss_list_price|ss_sales_price|ss_ext_discount_amt|ss_ext_sales_price|ss_ext_wholesale_cost|ss_ext_list_price|ss_ext_tax|ss_coupon_amt|ss_net_paid|ss_net_paid_inc_tax|ss_net_profit|
+---------------+---------------+----------+--------------+-----------+-----------+----------+-----------+-----------+----------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+-----------+-------------------+-------------+
|2450816        |31086          |6404      |37347         |1893734    |5674       |46861     |1          |160        |78              |17         |20.70            |31.87        |18.48         |0.00               |314.16            |351.90               |541.79           |6.28      |0.00         |314.16     |320.44             |-37.74       |
|2450816        |31086          |8252      |37347         |1893734    |5674       |46861     |1          |291        |78              |86         |24.94            |42.39        |2.11          |0.00               |181.46            |2144.84              |3645.54          |0.00      |0.00         |181.46     |181.46             |-1963.38     |
|2450816        |31086          |2515      |37347         |1893734    |5674       |46861     |1          |92         |78              |48         |41.52            |74.73        |47.82         |344.30             |2295.36           |1992.96              |3587.04          |175.59    |344.30       |1951.06    |2126.65            |-41.90       |
|2450816        |31086          |14852     |37347         |1893734    |5674       |46861     |1          |43         |78              |84         |92.14            |173.22       |129.91        |0.00               |10912.44          |7739.76              |14550.48         |654.74    |0.00         |10912.44   |11567.18           |3172.68      |
|2450816        |NULL           |7778      |NULL          |1893734    |NULL       |NULL      |1          |86         |78              |NULL       |NULL             |NULL         |NULL          |0.00               |NULL              |NULL                 |6706.80          |NULL      |0.00         |1810.80    |1847.01            |-3049.20     |
+---------------+---------------+----------+--------------+-----------+-----------+----------+-----------+-----------+----------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+-----------+-------------------+-------------+

=== DESCRIBE samples.tpcds_sf1.web_sales ===
+-------------------+------------+-------+
|col_name           |data_type   |comment|
+-------------------+------------+-------+
|ws_sold_date_sk    |int         |NULL   |
|ws_sold_time_sk    |int         |NULL   |
|ws_ship_date_sk    |int         |NULL   |
|ws_item_sk         |int         |NULL   |
|ws_bill_customer_sk|int         |NULL   |
|ws_bill_cdemo_sk   |int         |NULL   |
|ws_bill_hdemo_sk   |int         |NULL   |
|ws_bill_addr_sk    |int         |NULL   |
|ws_ship_customer_sk|int         |NULL   |
|ws_ship_cdemo_sk   |int         |NULL   |
|ws_ship_hdemo_sk   |int         |NULL   |
|ws_ship_addr_sk    |int         |NULL   |
|ws_web_page_sk     |int         |NULL   |
|ws_web_site_sk     |int         |NULL   |
|ws_ship_mode_sk    |int         |NULL   |
|ws_warehouse_sk    |int         |NULL   |
|ws_promo_sk        |int         |NULL   |
|ws_order_number    |bigint      |NULL   |
|ws_quantity        |int         |NULL   |
|ws_wholesale_cost  |decimal(7,2)|NULL   |
+-------------------+------------+-------+
only showing top 20 rows
--- 5 sample rows from samples.tpcds_sf1.web_sales ---
+---------------+---------------+---------------+----------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+--------------+--------------+---------------+---------------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+
|ws_sold_date_sk|ws_sold_time_sk|ws_ship_date_sk|ws_item_sk|ws_bill_customer_sk|ws_bill_cdemo_sk|ws_bill_hdemo_sk|ws_bill_addr_sk|ws_ship_customer_sk|ws_ship_cdemo_sk|ws_ship_hdemo_sk|ws_ship_addr_sk|ws_web_page_sk|ws_web_site_sk|ws_ship_mode_sk|ws_warehouse_sk|ws_promo_sk|ws_order_number|ws_quantity|ws_wholesale_cost|ws_list_price|ws_sales_price|ws_ext_discount_amt|ws_ext_sales_price|ws_ext_wholesale_cost|ws_ext_list_price|ws_ext_tax|ws_coupon_amt|ws_ext_ship_cost|ws_net_paid|ws_net_paid_inc_tax|ws_net_paid_inc_ship|ws_net_paid_inc_ship_tax|ws_net_profit|
+---------------+---------------+---------------+----------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+--------------+--------------+---------------+---------------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+
|2450816        |53247          |2450916        |10084     |29294              |700236          |7178            |10873          |23815              |867062          |5699            |47841          |58            |8             |20             |5              |20         |2227           |39         |82.55            |230.31       |80.60         |5838.69            |3143.40           |3219.45              |8982.09          |31.43     |0.00         |4041.57         |3143.40    |3174.83            |7184.97             |7216.40                 |-76.05       |
|2450816        |53247          |2450902        |614       |29294              |700236          |7178            |10873          |23815              |867062          |5699            |47841          |55            |22            |3              |2              |218        |2227           |92         |6.32             |9.48         |7.86          |149.04             |723.12            |581.44               |872.16           |50.61     |0.00         |43.24           |723.12     |773.73             |766.36              |816.97                  |141.68       |
|2450816        |53247          |2450834        |8110      |29294              |700236          |7178            |10873          |23815              |867062          |5699            |47841          |1             |16            |7              |5              |243        |2227           |34         |16.27            |45.55        |22.31         |790.16             |758.54            |553.18               |1548.70          |15.17     |0.00         |92.82           |758.54     |773.71             |851.36              |866.53                  |205.36       |
|2450816        |53247          |2450916        |2690      |29294              |700236          |7178            |10873          |23815              |867062          |5699            |47841          |31            |22            |18             |2              |83         |2227           |12         |32.82            |73.84        |25.84         |576.00             |310.08            |393.84               |886.08           |0.00      |0.00         |150.60          |310.08     |310.08             |460.68              |460.68                  |-83.76       |
|2450816        |53247          |2450868        |9973      |29294              |700236          |7178            |10873          |23815              |867062          |5699            |47841          |26            |16            |1              |1              |98         |2227           |25         |22.69            |23.37        |22.66         |17.75              |566.50            |567.25               |584.25           |45.32     |0.00         |274.50          |566.50     |611.82             |841.00              |886.32                  |-0.75        |
+---------------+---------------+---------------+----------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+--------------+--------------+---------------+---------------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+

=== DESCRIBE samples.tpcds_sf1.catalog_sales ===
+-------------------+------------+-------+
|col_name           |data_type   |comment|
+-------------------+------------+-------+
|cs_sold_date_sk    |int         |NULL   |
|cs_sold_time_sk    |int         |NULL   |
|cs_ship_date_sk    |int         |NULL   |
|cs_bill_customer_sk|int         |NULL   |
|cs_bill_cdemo_sk   |int         |NULL   |
|cs_bill_hdemo_sk   |int         |NULL   |
|cs_bill_addr_sk    |int         |NULL   |
|cs_ship_customer_sk|int         |NULL   |
|cs_ship_cdemo_sk   |int         |NULL   |
|cs_ship_hdemo_sk   |int         |NULL   |
|cs_ship_addr_sk    |int         |NULL   |
|cs_call_center_sk  |int         |NULL   |
|cs_catalog_page_sk |int         |NULL   |
|cs_ship_mode_sk    |int         |NULL   |
|cs_warehouse_sk    |int         |NULL   |
|cs_item_sk         |int         |NULL   |
|cs_promo_sk        |int         |NULL   |
|cs_order_number    |bigint      |NULL   |
|cs_quantity        |int         |NULL   |
|cs_wholesale_cost  |decimal(7,2)|NULL   |
+-------------------+------------+-------+
only showing top 20 rows
--- 5 sample rows from samples.tpcds_sf1.catalog_sales ---
+---------------+---------------+---------------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+-----------------+------------------+---------------+---------------+----------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+
|cs_sold_date_sk|cs_sold_time_sk|cs_ship_date_sk|cs_bill_customer_sk|cs_bill_cdemo_sk|cs_bill_hdemo_sk|cs_bill_addr_sk|cs_ship_customer_sk|cs_ship_cdemo_sk|cs_ship_hdemo_sk|cs_ship_addr_sk|cs_call_center_sk|cs_catalog_page_sk|cs_ship_mode_sk|cs_warehouse_sk|cs_item_sk|cs_promo_sk|cs_order_number|cs_quantity|cs_wholesale_cost|cs_list_price|cs_sales_price|cs_ext_discount_amt|cs_ext_sales_price|cs_ext_wholesale_cost|cs_ext_list_price|cs_ext_tax|cs_coupon_amt|cs_ext_ship_cost|cs_net_paid|cs_net_paid_inc_tax|cs_net_paid_inc_ship|cs_net_paid_inc_ship_tax|cs_net_profit|
+---------------+---------------+---------------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+-----------------+------------------+---------------+---------------+----------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+
|2450815        |45221          |2450846        |17065              |1702476         |2287            |24898          |1586               |1147320         |2331            |35342          |4                |68                |8              |4              |11554     |61         |1              |59         |99.98            |191.96       |55.66         |8041.70            |3283.94           |5898.82              |11325.64         |197.03    |0.00         |3057.38         |3283.94    |3480.97            |6341.32             |6538.35                 |-2614.88     |
|2450815        |45221          |2450856        |17065              |1702476         |2287            |24898          |1586               |1147320         |2331            |35342          |4                |27                |10             |4              |5563      |132        |1              |11         |45.19            |132.85       |29.22         |1139.93            |321.42            |497.09               |1461.35          |16.07     |0.00         |511.39          |321.42     |337.49             |832.81              |848.88                  |-175.67      |
|2450815        |45221          |2450828        |17065              |1702476         |2287            |24898          |1586               |1147320         |2331            |35342          |4                |46                |16             |1              |12022     |51         |1              |88         |17.61            |46.31        |42.60         |326.48             |3748.80           |1549.68              |4075.28          |112.46    |0.00         |488.40          |3748.80    |3861.26            |4237.20             |4349.66                 |2199.12      |
|2450815        |45221          |2450857        |17065              |1702476         |2287            |24898          |1586               |1147320         |2331            |35342          |4                |20                |4              |1              |7762      |93         |1              |16         |78.10            |128.86       |95.35         |536.16             |1525.60           |1249.60              |2061.76          |76.28     |0.00         |968.96          |1525.60    |1601.88            |2494.56             |2570.84                 |276.00       |
|2450815        |45221          |2450861        |17065              |1702476         |2287            |24898          |1586               |1147320         |2331            |35342          |4                |73                |2              |5              |15530     |16         |1              |29         |18.44            |34.11        |15.69         |534.18             |455.01            |534.76               |989.19           |4.55      |0.00         |415.28          |455.01     |459.56             |870.29              |874.84                  |-79.75       |
+---------------+---------------+---------------+-------------------+----------------+----------------+---------------+-------------------+----------------+----------------+---------------+-----------------+------------------+---------------+---------------+----------+-----------+---------------+-----------+-----------------+-------------+--------------+-------------------+------------------+---------------------+-----------------+----------+-------------+----------------+-----------+-------------------+--------------------+------------------------+-------------+

=== DESCRIBE samples.tpcds_sf1.item ===
+----------------+------------+-------+
|col_name        |data_type   |comment|
+----------------+------------+-------+
|i_item_sk       |int         |NULL   |
|i_item_id       |string      |NULL   |
|i_rec_start_date|date        |NULL   |
|i_rec_end_date  |date        |NULL   |
|i_item_desc     |string      |NULL   |
|i_current_price |decimal(7,2)|NULL   |
|i_wholesale_cost|decimal(7,2)|NULL   |
|i_brand_id      |int         |NULL   |
|i_brand         |string      |NULL   |
|i_class_id      |int         |NULL   |
|i_class         |string      |NULL   |
|i_category_id   |int         |NULL   |
|i_category      |string      |NULL   |
|i_manufact_id   |int         |NULL   |
|i_manufact      |string      |NULL   |
|i_size          |string      |NULL   |
|i_formulation   |string      |NULL   |
|i_color         |string      |NULL   |
|i_units         |string      |NULL   |
|i_container     |string      |NULL   |
+----------------+------------+-------+
only showing top 20 rows
--- 5 sample rows from samples.tpcds_sf1.item ---
+---------+----------------+----------------+--------------+----------------------------------------------------------------------------------------------------------------------+---------------+----------------+----------+-------------------+----------+----------+-------------+-----------+-------------+-------------+------+--------------------+--------+-------+-----------+------------+--------------+
|i_item_sk|i_item_id       |i_rec_start_date|i_rec_end_date|i_item_desc                                                                                                           |i_current_price|i_wholesale_cost|i_brand_id|i_brand            |i_class_id|i_class   |i_category_id|i_category |i_manufact_id|i_manufact   |i_size|i_formulation       |i_color |i_units|i_container|i_manager_id|i_product_name|
+---------+----------------+----------------+--------------+----------------------------------------------------------------------------------------------------------------------+---------------+----------------+----------+-------------------+----------+----------+-------------+-----------+-------------+-------------+------+--------------------+--------+-------+-----------+------------+--------------+
|1        |AAAAAAAABAAAAAAA|1997-10-27      |NULL          |Agricultural sites will not provide skills. Again                                                                     |0.55           |0.22            |7003002   |exportibrand #2    |3         |kids      |7            |Home       |113          |prioughtought|N/A   |5357922029965drab316|puff    |Tsp    |Unknown    |21          |ought         |
|2        |AAAAAAAACAAAAAAA|1997-10-27      |2000-10-26    |New, strong                                                                                                           |2.60           |0.85            |10002003  |importounivamalg #3|2         |camcorders|10           |Electronics|325          |antiablepri  |N/A   |cornsilk619514408573|midnight|Bundle |Unknown    |10          |able          |
|3        |AAAAAAAACAAAAAAA|2000-10-27      |NULL          |Absolute                                                                                                              |8.73           |4.53            |10002003  |importoedu pack #2 |2         |mens      |4            |Shoes      |140          |antiablepri  |large |860wheat227691609429|plum    |Bunch  |Unknown    |42          |pri           |
|4        |AAAAAAAAEAAAAAAA|1997-10-27      |1999-10-27    |Miles show only. Areas could stop british, local approaches. Ready                                                    |70.22          |56.87           |2003001   |exportiimporto #1  |3         |pants     |2            |Men        |69           |n stcally    |medium|9navajo6733308223729|antique |Cup    |Unknown    |82          |ese           |
|5        |AAAAAAAAEAAAAAAA|1999-10-28      |2001-10-26    |Sections would not want in a blocks. Elaborate days would not trip ancient mountains. Normal rules cannot happen long |1.82           |1.09            |6008006   |namelesscorp #6    |3         |mens watch|6            |Jewelry    |683          |prieingcally |N/A   |03445saddle064206076|powder  |Bundle |Unknown    |33          |anti          |
+---------+----------------+----------------+--------------+----------------------------------------------------------------------------------------------------------------------+---------------+----------------+----------+-------------------+----------+----------+-------------+-----------+-------------+-------------+------+--------------------+--------+-------+-----------+------------+--------------+

=== DESCRIBE samples.tpcds_sf1.date_dim ===
+-------------------+---------+-------+
|col_name           |data_type|comment|
+-------------------+---------+-------+
|d_date_sk          |int      |NULL   |
|d_date_id          |string   |NULL   |
|d_date             |date     |NULL   |
|d_month_seq        |int      |NULL   |
|d_week_seq         |int      |NULL   |
|d_quarter_seq      |int      |NULL   |
|d_year             |int      |NULL   |
|d_dow              |int      |NULL   |
|d_moy              |int      |NULL   |
|d_dom              |int      |NULL   |
|d_qoy              |int      |NULL   |
|d_fy_year          |int      |NULL   |
|d_fy_quarter_seq   |int      |NULL   |
|d_fy_week_seq      |int      |NULL   |
|d_day_name         |string   |NULL   |
|d_quarter_name     |string   |NULL   |
|d_holiday          |string   |NULL   |
|d_weekend          |string   |NULL   |
|d_following_holiday|string   |NULL   |
|d_first_dom        |int      |NULL   |
+-------------------+---------+-------+
only showing top 20 rows
--- 5 sample rows from samples.tpcds_sf1.date_dim ---
+---------+----------------+----------+-----------+----------+-------------+------+-----+-----+-----+-----+---------+----------------+-------------+----------+--------------+---------+---------+-------------------+-----------+----------+-------------+-------------+-------------+--------------+---------------+-----------------+--------------+
|d_date_sk|d_date_id       |d_date    |d_month_seq|d_week_seq|d_quarter_seq|d_year|d_dow|d_moy|d_dom|d_qoy|d_fy_year|d_fy_quarter_seq|d_fy_week_seq|d_day_name|d_quarter_name|d_holiday|d_weekend|d_following_holiday|d_first_dom|d_last_dom|d_same_day_ly|d_same_day_lq|d_current_day|d_current_week|d_current_month|d_current_quarter|d_current_year|
+---------+----------------+----------+-----------+----------+-------------+------+-----+-----+-----+-----+---------+----------------+-------------+----------+--------------+---------+---------+-------------------+-----------+----------+-------------+-------------+-------------+--------------+---------------+-----------------+--------------+
|2415022  |AAAAAAAAOKJNECAA|1900-01-02|0          |1         |1            |1900  |1    |1    |2    |1    |1900     |1               |1            |Monday    |1900Q1        |N        |N        |Y                  |2415021    |2415020   |2414657      |2414930      |N            |N             |N              |N                |N             |
|2415023  |AAAAAAAAPKJNECAA|1900-01-03|0          |1         |1            |1900  |2    |1    |3    |1    |1900     |1               |1            |Tuesday   |1900Q1        |N        |N        |N                  |2415021    |2415020   |2414658      |2414931      |N            |N             |N              |N                |N             |
|2415024  |AAAAAAAAALJNECAA|1900-01-04|0          |1         |1            |1900  |3    |1    |4    |1    |1900     |1               |1            |Wednesday |1900Q1        |N        |N        |N                  |2415021    |2415020   |2414659      |2414932      |N            |N             |N              |N                |N             |
|2415025  |AAAAAAAABLJNECAA|1900-01-05|0          |1         |1            |1900  |4    |1    |5    |1    |1900     |1               |1            |Thursday  |1900Q1        |N        |N        |N                  |2415021    |2415020   |2414660      |2414933      |N            |N             |N              |N                |N             |
|2415026  |AAAAAAAACLJNECAA|1900-01-06|0          |1         |1            |1900  |5    |1    |6    |1    |1900     |1               |1            |Friday    |1900Q1        |N        |Y        |N                  |2415021    |2415020   |2414661      |2414934      |N            |N             |N              |N                |N             |
+---------+----------------+----------+-----------+----------+-------------+------+-----+-----+-----+-----+---------+----------------+-------------+----------+--------------+---------+---------+-------------------+-----------+----------+-------------+-------------+-------------+--------------+---------------+-----------------+--------------+

=== DESCRIBE samples.tpcds_sf1.customer_address ===
+----------------+------------+-------+
|col_name        |data_type   |comment|
+----------------+------------+-------+
|ca_address_sk   |int         |NULL   |
|ca_address_id   |string      |NULL   |
|ca_street_number|string      |NULL   |
|ca_street_name  |string      |NULL   |
|ca_street_type  |string      |NULL   |
|ca_suite_number |string      |NULL   |
|ca_city         |string      |NULL   |
|ca_county       |string      |NULL   |
|ca_state        |string      |NULL   |
|ca_zip          |string      |NULL   |
|ca_country      |string      |NULL   |
|ca_gmt_offset   |decimal(5,2)|NULL   |
|ca_location_type|string      |NULL   |
+----------------+------------+-------+

--- 5 sample rows from samples.tpcds_sf1.customer_address ---
+-------------+----------------+----------------+--------------+--------------+---------------+-------------+----------------+--------+------+-------------+-------------+----------------+
|ca_address_sk|ca_address_id   |ca_street_number|ca_street_name|ca_street_type|ca_suite_number|ca_city      |ca_county       |ca_state|ca_zip|ca_country   |ca_gmt_offset|ca_location_type|
+-------------+----------------+----------------+--------------+--------------+---------------+-------------+----------------+--------+------+-------------+-------------+----------------+
|1            |AAAAAAAABAAAAAAA|283             |Main Willow   |Ln            |Suite Y        |Maple Grove  |Lamb County     |TX      |78252 |United States|-6.00        |condo           |
|2            |AAAAAAAACAAAAAAA|420             |5th West      |Lane          |Suite 180      |Springfield  |Clark County    |IN      |49303 |United States|-5.00        |apartment       |
|3            |AAAAAAAADAAAAAAA|269             |Center        |Dr.           |Suite D        |Hopewell     |Strafford County|NH      |01187 |United States|-5.00        |apartment       |
|4            |AAAAAAAAEAAAAAAA|204             |2nd Spruce    |Way           |Suite B        |Mountain View|Putnam County   |OH      |44466 |United States|-5.00        |apartment       |
|5            |AAAAAAAAFAAAAAAA|851             |Sycamore      |Lane          |Suite 250      |Oak Hill     |Randolph County |IN      |47838 |United States|-5.00        |apartment       |
+-------------+----------------+----------------+--------------+--------------+---------------+-------------+----------------+--------+------+-------------+-------------+----------------+
=== Row counts ===
samples.tpcds_sf1.store_sales: 2879789
samples.tpcds_sf1.web_sales: 718931
samples.tpcds_sf1.catalog_sales: 1439935
samples.tpcds_sf1.item: 18000
samples.tpcds_sf1.date_dim: 73049
samples.tpcds_sf1.customer_address: 50000
=== samples.tpcds_sf1.store_sales: date range and null counts ===
missing expected columns: []
+---------------+----------+----------+-----------+------------------+
|ss_sold_date_sk|ss_item_sk|ss_addr_sk|ss_quantity|ss_ext_sales_price|
+---------------+----------+----------+-----------+------------------+
|128951         |0         |129081    |129481     |129134            |
+---------------+----------+----------+-----------+------------------+

+-------------+-------------+
|min_sale_date|max_sale_date|
+-------------+-------------+
|1998-01-02   |2003-01-02   |
+-------------+-------------+

=== samples.tpcds_sf1.web_sales: date range and null counts ===
missing expected columns: []
+---------------+----------+---------------+-----------+------------------+
|ws_sold_date_sk|ws_item_sk|ws_bill_addr_sk|ws_quantity|ws_ext_sales_price|
+---------------+----------+---------------+-----------+------------------+
|171            |0         |203            |180        |163               |
+---------------+----------+---------------+-----------+------------------+

+-------------+-------------+
|min_sale_date|max_sale_date|
+-------------+-------------+
|1998-01-02   |2003-01-02   |
+-------------+-------------+

=== samples.tpcds_sf1.catalog_sales: date range and null counts ===
missing expected columns: []
+---------------+----------+---------------+-----------+------------------+
|cs_sold_date_sk|cs_item_sk|cs_bill_addr_sk|cs_quantity|cs_ext_sales_price|
+---------------+----------+---------------+-----------+------------------+
|7255           |0         |7290           |7319       |7318              |
+---------------+----------+---------------+-----------+------------------+

+-------------+-------------+
|min_sale_date|max_sale_date|
+-------------+-------------+
|1998-01-01   |2003-01-08   |
+-------------+-------------+
=== Distinct dimension values ===
+-------------------+
|distinct_categories|
+-------------------+
|                 10|
+-------------------+

+---------------+
|distinct_states|
+---------------+
|             51|
+---------------+
