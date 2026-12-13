import {expect, test} from '@playwright/test';

test('explores synthetic dashboard, comparison and market analysis', async ({page}) => {
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Acme Technologies'})).toBeVisible();
  await expect(page.getByText('Synthetic workspace')).toBeVisible();
  await page.getByRole('button', {name: 'Refresh news'}).click();
  await expect(page.getByText('Headlines are up to date.')).toBeVisible();
  await page.getByRole('combobox', {name: 'Sentiment'}).selectOption('negative');
  await expect(page.locator('tbody .positive')).toHaveCount(0);
  await page.getByRole('link', {name: 'Compare', exact: true}).click();
  await page.getByRole('checkbox', {name: 'ACME'}).check();
  await page.getByRole('checkbox', {name: 'NOVA'}).check();
  await expect(page.getByRole('heading', {name: 'Coverage'})).toBeVisible();
  await page.getByRole('link', {name: 'Sentiment & returns'}).click();
  await page.getByRole('combobox', {name: 'Company'}).selectOption('ACME');
  await expect(page.getByRole('heading', {name: 'Sentiment versus adjusted-close return'})).toBeVisible();
});

test('searches by company name on a mobile viewport', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto('/');
  await page.getByRole('searchbox').or(page.getByRole('textbox', {name: 'Find a company'})).fill('Nova');
  await page.getByRole('button', {name: 'NOVA Nova Retail'}).click();
  await expect(page.getByRole('heading', {name: 'Nova Retail'})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
