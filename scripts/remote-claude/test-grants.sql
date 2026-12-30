-- Lets the developer account create and use test and preview databases only.
GRANT ALL PRIVILEGES ON `%\_test%`.* TO 'joel'@'localhost';
GRANT ALL PRIVILEGES ON `%\_preview\_%`.* TO 'joel'@'localhost';
