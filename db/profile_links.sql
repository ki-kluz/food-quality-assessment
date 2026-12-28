-- Только явные соответствия исходного каталога. Не восстанавливать снятые отметки при перезапуске.
INSERT INTO ingredient_allergens(ingredient_id, allergen_id)
SELECT i.id, a.id FROM (VALUES
  ('молоко','Молоко'), ('молоко сухое','Молоко'), ('молоко сгущенное','Молоко'),
  ('молочный белок','Молоко'), ('сливки','Молоко'), ('сыворотка молочная','Молоко'),
  ('яйцо','Яйца'), ('арахис','Арахис'), ('рыба','Рыба'), ('белок соевый','Соя')
) AS mapping(ingredient, feature)
JOIN ingredient i ON i.name=mapping.ingredient AND NOT i.archived
JOIN allergens a ON a.name=mapping.feature
ON CONFLICT DO NOTHING;

INSERT INTO ingredient_restrictions(ingredient_id, restriction_id)
SELECT i.id, r.id FROM (VALUES
  ('молоко','Лактоза'), ('лактоза','Лактоза'), ('молоко сухое','Лактоза'),
  ('клейковина','Глютен'), ('мука пшеничная','Глютен'), ('сахар','Добавленный сахар'),
  ('кофеин','Кофеин'), ('подсластитель','Подсластители'), ('e951','Подсластители'),
  ('e955','Подсластители'), ('e102','Искусственные красители')
) AS mapping(ingredient, feature)
JOIN ingredient i ON i.name=mapping.ingredient AND NOT i.archived
JOIN restrictions r ON r.name=mapping.feature
ON CONFLICT DO NOTHING;
