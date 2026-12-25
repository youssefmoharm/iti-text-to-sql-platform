-- Second evaluation database: a wholesale company with staff, stock, orders and returns.
-- It has no tenant_code column, like a tenant that registers a database of its own.
CREATE TABLE departments (id INT PRIMARY KEY, name TEXT NOT NULL, budget NUMERIC(14,2) NOT NULL);
CREATE TABLE employees (
  id INT PRIMARY KEY, full_name TEXT NOT NULL, job_title TEXT NOT NULL,
  department_id INT NOT NULL REFERENCES departments(id), manager_id INT REFERENCES employees(id),
  hired_on DATE NOT NULL, salary NUMERIC(12,2) NOT NULL);
CREATE TABLE suppliers (id INT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL);
CREATE TABLE categories (id INT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE products (
  id INT PRIMARY KEY, sku TEXT NOT NULL, name TEXT NOT NULL,
  category_id INT NOT NULL REFERENCES categories(id), supplier_id INT NOT NULL REFERENCES suppliers(id),
  unit_price NUMERIC(10,2) NOT NULL, discontinued BOOLEAN NOT NULL);
CREATE TABLE warehouses (id INT PRIMARY KEY, city TEXT NOT NULL, capacity INT NOT NULL);
CREATE TABLE stock (
  warehouse_id INT NOT NULL REFERENCES warehouses(id), product_id INT NOT NULL REFERENCES products(id),
  quantity INT NOT NULL, PRIMARY KEY (warehouse_id, product_id));
CREATE TABLE sales_orders (
  id INT PRIMARY KEY, customer_name TEXT NOT NULL, employee_id INT NOT NULL REFERENCES employees(id),
  ordered_at TIMESTAMP NOT NULL, status TEXT NOT NULL, channel TEXT NOT NULL);
CREATE TABLE order_lines (
  id INT PRIMARY KEY, order_id INT NOT NULL REFERENCES sales_orders(id), product_id INT NOT NULL REFERENCES products(id),
  quantity INT NOT NULL, unit_price NUMERIC(10,2) NOT NULL, discount_percent NUMERIC(5,2) NOT NULL);
CREATE TABLE returns (
  id INT PRIMARY KEY, order_line_id INT NOT NULL REFERENCES order_lines(id),
  returned_on DATE NOT NULL, reason TEXT NOT NULL, refund_amount NUMERIC(12,2) NOT NULL);
