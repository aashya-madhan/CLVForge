-- =============================================================================
-- CLVForge – Seed / Reference Data
-- Run order: 03 (after schema.sql)
-- =============================================================================

SET search_path TO clv, public;

-- ---------------------------------------------------------------------------
-- Channels
-- ---------------------------------------------------------------------------
INSERT INTO clv.channels (channel_name) VALUES
    ('organic_search'),
    ('paid_search'),
    ('email'),
    ('social_media'),
    ('referral'),
    ('direct'),
    ('affiliate'),
    ('display')
ON CONFLICT (channel_name) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Segments
-- ---------------------------------------------------------------------------
INSERT INTO clv.segments (segment_name, description) VALUES
    ('champions',        'Bought recently, buy often, spend the most'),
    ('loyal_customers',  'Buy on a regular basis, respond well to promotions'),
    ('potential_loyalists','Recent customers with average frequency'),
    ('new_customers',    'Bought recently but not often'),
    ('promising',        'Recent shoppers who haven''t spent much'),
    ('needs_attention',  'Above average recency, frequency and monetary values, inactive for some time'),
    ('about_to_sleep',   'Below average recency, frequency and monetary values'),
    ('at_risk',          'Bought often and spent big amounts, but long time ago'),
    ('cannot_lose_them', 'Made biggest purchases, haven''t returned for a long time'),
    ('hibernating',      'Last purchase was long ago, low spend'),
    ('lost',             'Lowest recency, frequency and monetary scores')
ON CONFLICT (segment_name) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Regions
-- ---------------------------------------------------------------------------
INSERT INTO clv.regions (region_name, country) VALUES
    ('North America – US East',   'United States'),
    ('North America – US West',   'United States'),
    ('North America – Canada',    'Canada'),
    ('Europe – UK',               'United Kingdom'),
    ('Europe – DACH',             'Germany'),
    ('Europe – France',           'France'),
    ('Europe – Nordics',          'Sweden'),
    ('Asia Pacific – ANZ',        'Australia'),
    ('Asia Pacific – SEA',        'Singapore'),
    ('Latin America – Brazil',    'Brazil'),
    ('Latin America – Mexico',    'Mexico'),
    ('Middle East – UAE',         'United Arab Emirates')
ON CONFLICT (region_name) DO NOTHING;
